/**
 * 网关配置：默认值 + config.json 持久化 + 环境变量覆盖。
 *
 * 优先级：环境变量 > config.json > 代码默认值
 */

import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, isAbsolute, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
export const NODE_ROOT = resolve(here, "..");
export const REPO_ROOT = resolve(NODE_ROOT, "..");
export const SERVER_ROOT = join(REPO_ROOT, "server");
export const DATA_DIR = join(NODE_ROOT, "data");
export const CONFIG_PATH = join(DATA_DIR, "config.json");

const DEFAULTS = {
  gatewayPort: 8711,
  gatewayHost: "0.0.0.0",
  engineHost: "127.0.0.1",
  enginePort: 8710,
  enginePython: "",
  autoStartEngine: true,
  discoveryPort: 47777,
  serviceName: "MusicSplit",
};

function toInt(value, fallback, { min = 1, max = 65535 } = {}) {
  const parsed = Number.parseInt(String(value ?? ""), 10);
  if (!Number.isFinite(parsed) || parsed < min || parsed > max) {
    return fallback;
  }
  return parsed;
}

function toBool(value, fallback) {
  if (value === undefined || value === null || value === "") {
    return fallback;
  }
  const text = String(value).toLowerCase();
  if (["1", "true", "yes", "on"].includes(text)) return true;
  if (["0", "false", "no", "off"].includes(text)) return false;
  return fallback;
}

function readSaved() {
  if (!existsSync(CONFIG_PATH)) {
    return {};
  }
  try {
    const raw = readFileSync(CONFIG_PATH, "utf8");
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed;
    }
    console.warn("[config] config.json 内容不是对象，已忽略。");
    return {};
  } catch (error) {
    console.warn(`[config] 读取 config.json 失败，使用默认值: ${error.message}`);
    return {};
  }
}

export function loadConfig() {
  const saved = readSaved();
  const env = process.env;

  const config = {
    gatewayPort: toInt(env.MUSICSPLIT_GATEWAY_PORT, toInt(saved.gatewayPort, DEFAULTS.gatewayPort)),
    gatewayHost: env.MUSICSPLIT_GATEWAY_HOST || saved.gatewayHost || DEFAULTS.gatewayHost,
    engineHost: env.MUSICSPLIT_ENGINE_HOST || saved.engineHost || DEFAULTS.engineHost,
    enginePort: toInt(env.MUSICSPLIT_ENGINE_PORT, toInt(saved.enginePort, DEFAULTS.enginePort)),
    enginePython: env.MUSICSPLIT_PYTHON || saved.enginePython || DEFAULTS.enginePython,
    autoStartEngine: toBool(env.MUSICSPLIT_AUTO_START, toBool(saved.autoStartEngine, DEFAULTS.autoStartEngine)),
    discoveryPort: toInt(env.MUSICSPLIT_DISCOVERY_PORT, toInt(saved.discoveryPort, DEFAULTS.discoveryPort)),
    serviceName: env.MUSICSPLIT_SERVICE_NAME || saved.serviceName || DEFAULTS.serviceName,
  };
  return config;
}

export function saveConfig(patch) {
  const current = { ...loadConfig(), ...readSaved() };
  const next = { ...current };

  if (patch.engineHost !== undefined) {
    const value = String(patch.engineHost).trim();
    if (!value) {
      throw new Error("engineHost 不能为空");
    }
    next.engineHost = value;
  }
  if (patch.enginePort !== undefined) {
    next.enginePort = toInt(patch.enginePort, current.enginePort);
  }
  if (patch.enginePython !== undefined) {
    const value = String(patch.enginePython).trim();
    if (!isAllowedEnginePython(value)) {
      throw new Error(
        "enginePython 只允许仓库内部或名为 python 的解释器；自定义路径请通过 MUSICSPLIT_PYTHON 环境变量设置。",
      );
    }
    next.enginePython = value;
  }
  if (patch.autoStartEngine !== undefined) {
    next.autoStartEngine = toBool(patch.autoStartEngine, current.autoStartEngine);
  }
  if (patch.serviceName !== undefined) {
    const value = String(patch.serviceName).trim();
    if (!value) {
      throw new Error("serviceName 不能为空");
    }
    next.serviceName = value;
  }

  mkdirSync(DATA_DIR, { recursive: true });
  writeFileSync(CONFIG_PATH, JSON.stringify(next, null, 2), "utf8");
  return next;
}

export function engineBaseUrl(config) {
  const host = config.engineHost.includes(":") && !config.engineHost.startsWith("[") ? `[${config.engineHost}]` : config.engineHost;
  return `http://${host}:${config.enginePort}`;
}

/** 判断 target 是否位于 root 目录内（防止路径穿越）。 */
function isPathInside(root, target) {
  const rel = relative(root, target);
  return rel === "" || (!rel.startsWith("..") && !isAbsolute(rel));
}

/**
 * 限制可通过 HTTP 修改的解释器路径，避免把 /gw/config 变成任意程序执行入口。
 * 允许：仓库内路径、名为 python/python3/python3.x(.exe) 的解释器、
 * 或环境变量 MUSICSPLIT_PYTHON 显式指定的路径。
 */
function isAllowedEnginePython(value) {
  if (!value) {
    return true;
  }
  if (!existsSync(value)) {
    return false;
  }
  const target = resolve(value);
  if (isPathInside(SERVER_ROOT, target)) {
    return true;
  }
  const name = target.split(/[\\/]/).pop() ?? "";
  if (/^python(3(\.\d+)?)?(\.exe)?$/i.test(name)) {
    return true;
  }
  const configured = process.env.MUSICSPLIT_PYTHON;
  if (configured && resolve(configured) === target) {
    return true;
  }
  return false;
}