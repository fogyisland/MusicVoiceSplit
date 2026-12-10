/**
 * MusicSplit 网关 HTTP 服务。
 *
 * 职责：
 * 1. 托管 Web 控制台（public/）
 * 2. 把 /api/* 透明代理到 Python 分离引擎（含大文件上传流、SSE 进度、音频 Range 播放）
 * 3. 提供 /gw/* 网关自身的管理接口（配置、引擎启停、局域网信息）
 * 4. 通过 UDP 广播让安卓端自动发现
 */

import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer, request as httpRequest } from "node:http";
import { createSocket } from "node:dgram";
import { extname, join, normalize, resolve } from "node:path";
import { hostname, networkInterfaces } from "node:os";

import { NODE_ROOT, engineBaseUrl, loadConfig, saveConfig } from "./config.mjs";
import { EngineManager } from "./engine-manager.mjs";

const PUBLIC_DIR = join(NODE_ROOT, "public");
const MIME = {
  ".html": "text/html; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
  ".woff2": "font/woff2",
  ".map": "application/json; charset=utf-8",
};

let config = loadConfig();
const manager = new EngineManager(() => config, () => {});
let beacon = null;

function lanAddresses() {
  const result = [];
  const interfaces = networkInterfaces();
  for (const [name, entries] of Object.entries(interfaces)) {
    if (!entries) continue;
    for (const entry of entries) {
      if (entry.family !== "IPv4" || entry.internal) continue;
      result.push({ name, address: entry.address });
    }
  }
  return result;
}

function gatewayInfo() {
  return {
    service: config.serviceName,
    kind: "gateway",
    version: "1.0.0",
    port: config.gatewayPort,
    engine: {
      url: engineBaseUrl(config),
      host: config.engineHost,
      port: config.enginePort,
      managed: manager.logs.length > 0,
    },
    lan: lanAddresses(),
    discoveryPort: config.discoveryPort,
    access: lanAddresses().map((item) => `http://${item.address}:${config.gatewayPort}/`),
    autoStartEngine: config.autoStartEngine,
  };
}

function json(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "content-length": Buffer.byteLength(body),
    "cache-control": "no-store",
  });
  res.end(body);
}

/** 从 Host 头里取出主机名（去掉端口与 IPv6 方括号差异）。 */
function requestHostname(req) {
  const raw = String(req.headers.host ?? "").trim();
  if (!raw) {
    return "";
  }
  try {
    return new URL(`http://${raw}`).hostname.toLowerCase();
  } catch {
    return "";
  }
}

/**
 * 管理接口的请求来源校验：
 * 1. Host 必须是本机、localhost 或当前局域网地址，防止 DNS rebinding；
 * 2. 浏览器请求的 Origin 必须与 Host 一致，防止跨站请求伪造。
 * 非浏览器客户端（不带 Origin）只要 Host 合法即可通过。
 */
function assertSecureRequest(req) {
  const allowed = new Set(["127.0.0.1", "localhost", "::1", "[::1]", hostname().toLowerCase()]);
  for (const item of lanAddresses()) {
    allowed.add(item.address.toLowerCase());
  }
  if (config.gatewayHost && config.gatewayHost !== "0.0.0.0") {
    allowed.add(config.gatewayHost.toLowerCase());
  }
  const current = requestHostname(req);
  if (!current || !allowed.has(current)) {
    throw new Error("只接受来自本机或局域网地址的管理请求");
  }
  const origin = req.headers.origin;
  if (origin) {
    let parsed;
    try {
      parsed = new URL(origin);
    } catch {
      throw new Error("非法的 Origin");
    }
    if (parsed.host.toLowerCase() !== String(req.headers.host ?? "").trim().toLowerCase()) {
      throw new Error("跨站管理请求被拒绝");
    }
  }
}

async function readJsonBody(req, limit = 64 * 1024) {
  const contentType = String(req.headers["content-type"] ?? "").toLowerCase();
  if (!contentType.includes("application/json")) {
    throw new Error("请求体必须是 application/json");
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > limit) {
      throw new Error("请求体过大");
    }
    chunks.push(chunk);
  }
  if (!chunks.length) {
    return {};
  }
  const text = Buffer.concat(chunks).toString("utf8").trim();
  if (!text) {
    return {};
  }
  const parsed = JSON.parse(text);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("请求体必须是 JSON 对象");
  }
  return parsed;
}

/** 把请求原样转发给引擎，响应流式回写（保留 Range、SSE）。 */
function proxyToEngine(req, res, clientIp) {
  const base = new URL(engineBaseUrl(config));
  const headers = { ...req.headers, host: `${base.hostname}:${base.port}` };
  headers["x-forwarded-for"] = clientIp ?? "";
  headers["x-musicsplit-gateway"] = "1";
  delete headers.connection;

  const upstream = httpRequest(
    {
      protocol: base.protocol,
      hostname: base.hostname.replace(/^\[|\]$/g, ""),
      port: base.port,
      method: req.method,
      path: req.url,
      headers,
    },
    (upstreamRes) => {
      res.writeHead(upstreamRes.statusCode ?? 502, upstreamRes.headers);
      upstreamRes.pipe(res);
    },
  );

  upstream.on("error", (error) => {
    if (!res.headersSent) {
      json(res, 502, {
        detail: `无法连接分离引擎 (${engineBaseUrl(config)})：${error.message}。请在网关界面点击「启动引擎」。`,
      });
    } else {
      res.destroy();
    }
  });

  req.on("aborted", () => upstream.destroy());
  req.pipe(upstream);
}

function serveStatic(req, res, pathname) {
  let relative;
  try {
    relative = decodeURIComponent(pathname);
  } catch {
    json(res, 400, { detail: "非法路径编码" });
    return;
  }
  if (relative === "/" || relative === "") {
    relative = "/index.html";
  }
  // 显式拦截目录穿越，避免与 SPA 回退混淆
  if (/(^|[\\/])\.\.([\\/]|$)/.test(relative) || relative.includes("\0")) {
    json(res, 400, { detail: "非法路径" });
    return;
  }
  const safePath = normalize(relative).replace(/^(\.\.[/\\])+/, "");
  let filePath = resolve(PUBLIC_DIR, `.${safePath}`);
  if (!filePath.startsWith(PUBLIC_DIR)) {
    json(res, 403, { detail: "禁止访问" });
    return;
  }
  if (!existsSync(filePath) || statSync(filePath).isDirectory()) {
    // 只有无扩展名的路径才回退到首页（SPA 风格），静态资源缺失应返回 404
    const hasExtension = extname(relative) !== "";
    if (!hasExtension && existsSync(join(PUBLIC_DIR, "index.html"))) {
      filePath = join(PUBLIC_DIR, "index.html");
    } else {
      json(res, 404, { detail: "资源不存在" });
      return;
    }
  }
  const stats = statSync(filePath);
  const ext = extname(filePath).toLowerCase();
  res.writeHead(200, {
    "content-type": MIME[ext] ?? "application/octet-stream",
    "content-length": stats.size,
    "cache-control": ext === ".html" ? "no-cache" : "public, max-age=300",
  });
  createReadStream(filePath).pipe(res);
}

async function handleGatewayApi(req, res, pathname) {
  if (req.method === "POST") {
    try {
      assertSecureRequest(req);
    } catch (error) {
      json(res, 403, { detail: error.message });
      return true;
    }
  }
  if (pathname === "/gw/info" && req.method === "GET") {
    json(res, 200, gatewayInfo());
    return true;
  }
  if (pathname === "/gw/config" && req.method === "GET") {
    json(res, 200, {
      config: {
        ...config,
        enginePython: config.enginePython,
      },
      engineUrl: engineBaseUrl(config),
    });
    return true;
  }
  if (pathname === "/gw/config" && req.method === "POST") {
    try {
      const body = await readJsonBody(req);
      const previousPort = config.enginePort;
      saveConfig(body);
      config = loadConfig();
      if (body.enginePort !== undefined && Number(config.enginePort) !== Number(previousPort)) {
        await manager.stop({ silent: true });
        await manager.ensureStarted({ force: true });
      }
      json(res, 200, { config, engineUrl: engineBaseUrl(config) });
    } catch (error) {
      json(res, 400, { detail: error.message });
    }
    return true;
  }
  if (pathname === "/gw/engine" && req.method === "GET") {
    const health = await manager.health();
    json(res, 200, {
      health,
      logs: manager.logs.slice(-120),
      lastError: manager.lastError,
    });
    return true;
  }
  if (pathname === "/gw/engine/start" && req.method === "POST") {
    const result = await manager.ensureStarted({ force: true });
    json(res, 200, { result, health: await manager.health(), logs: manager.logs.slice(-60) });
    return true;
  }
  if (pathname === "/gw/engine/stop" && req.method === "POST") {
    const result = await manager.stop();
    json(res, 200, { result });
    return true;
  }
  if (pathname === "/gw/engine/restart" && req.method === "POST") {
    const result = await manager.restart();
    json(res, 200, { result, health: await manager.health(), logs: manager.logs.slice(-60) });
    return true;
  }
  return false;
}

function startBeacon() {
  const socket = createSocket({ type: "udp4" });
  const send = () => {
    const payload = Buffer.from(
      JSON.stringify({
        service: config.serviceName,
        kind: "gateway",
        version: "1.0.0",
        port: config.gatewayPort,
        enginePort: config.enginePort,
        path: "/api",
      }),
      "utf8",
    );
    try {
      socket.send(payload, 0, payload.length, config.discoveryPort, "255.255.255.255");
    } catch (error) {
      if (error.code !== "EACCES" && error.code !== "ENETUNREACH") {
        console.warn(`[beacon] 广播失败: ${error.message}`);
      }
    }
  };
  socket.on("error", (error) => {
    console.warn(`[beacon] ${error.message}`);
  });
  socket.bind(() => {
    try {
      socket.setBroadcast(true);
    } catch (error) {
      console.warn(`[beacon] 无法开启广播: ${error.message}`);
    }
    send();
    beacon = setInterval(send, 3000);
    beacon.unref?.();
  });
  return socket;
}

let beaconSocket = null;

const server = createServer(async (req, res) => {
  const clientIp = req.socket.remoteAddress ?? "";
  const url = new URL(req.url ?? "/", `http://${req.headers.host ?? "localhost"}`);
  const pathname = url.pathname;

  try {
    if (pathname.startsWith("/gw/")) {
      const handled = await handleGatewayApi(req, res, pathname);
      if (!handled) {
        json(res, 404, { detail: `未知网关接口: ${pathname}` });
      }
      return;
    }
    if (pathname.startsWith("/api/")) {
      proxyToEngine(req, res, clientIp);
      return;
    }
    if (req.method !== "GET" && req.method !== "HEAD") {
      json(res, 405, { detail: "方法不允许" });
      return;
    }
    serveStatic(req, res, pathname);
  } catch (error) {
    console.error(`[gateway] 处理 ${pathname} 失败: ${error.stack ?? error.message}`);
    if (!res.headersSent) {
      json(res, 500, { detail: `网关内部错误: ${error.message}` });
    } else {
      res.destroy();
    }
  }
});

server.on("clientError", (error, socket) => {
  if (socket.writable) {
    socket.end("HTTP/1.1 400 Bad Request\r\n\r\n");
  }
  console.warn(`[gateway] 客户端错误: ${error.message}`);
});

server.listen(config.gatewayPort, config.gatewayHost, async () => {
  console.log("");
  console.log("  MusicSplit 网关已启动");
  console.log(`  本机访问:   http://127.0.0.1:${config.gatewayPort}/`);
  for (const item of lanAddresses()) {
    console.log(`  局域网访问: http://${item.address}:${config.gatewayPort}/  (${item.name})`);
  }
  console.log(`  分离引擎:   ${engineBaseUrl(config)}`);
  console.log("");
  beaconSocket = startBeacon();
  const result = await manager.ensureStarted();
  if (!result.reachable) {
    console.warn(`[gateway] 引擎未就绪: ${result.error ?? result.reason ?? "未知原因"}`);
  } else {
    console.log("[gateway] 分离引擎已就绪。");
  }
});

let shuttingDown = false;

async function shutdown(signal) {
  if (shuttingDown) {
    return;
  }
  shuttingDown = true;
  console.log(`\n[gateway] 收到 ${signal}，正在退出…`);
  if (beacon) {
    clearInterval(beacon);
  }
  try {
    beaconSocket?.close();
  } catch {
    // 忽略关闭错误
  }
  try {
    await manager.stop({ silent: true });
  } catch (error) {
    console.warn(`[gateway] 停止引擎失败: ${error.message}`);
  }
  manager.dispose();
  server.close(() => process.exit(0));
  server.closeIdleConnections?.();
  // 给引擎优雅退出留出时间；SSE 等长连接最多等 15 秒
  setTimeout(() => process.exit(0), 15000).unref();
}

process.on("SIGINT", () => {
  void shutdown("SIGINT");
});
process.on("SIGTERM", () => {
  void shutdown("SIGTERM");
});
process.on("uncaughtException", (error) => {
  console.error(`[gateway] 未捕获异常: ${error.stack ?? error.message}`);
});
process.on("unhandledRejection", (reason) => {
  console.error(`[gateway] 未处理的 Promise 拒绝: ${reason}`);
});
