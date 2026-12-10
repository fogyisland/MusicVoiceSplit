/**
 * 分离引擎进程管理：启动、监控、重启本地 Python 服务。
 *
 * 网关只负责"把引擎拉起来并保持可用"，实际分离算力全部在引擎里。
 */

import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";

import { SERVER_ROOT, NODE_ROOT, engineBaseUrl } from "./config.mjs";

const MAX_LOG_LINES = 300;
const HEALTH_TIMEOUT_MS = 2500;

export class EngineManager {
  /**
   * @param {ReturnType<import("./config.mjs").loadConfig>} getConfig
   */
  constructor(getConfig, onConfigChange) {
    this._getConfig = getConfig;
    this._onConfigChange = onConfigChange;
    this._child = null;
    this._logs = [];
    this._lastError = "";
    this._starting = false;
    this._stopping = false;
    this._external = false;
  }

  get logs() {
    return [...this._logs];
  }

  get lastError() {
    return this._lastError;
  }

  _log(line) {
    const text = String(line).replace(/\r/g, "").trimEnd();
    if (!text) {
      return;
    }
    const stamp = new Date().toISOString().slice(11, 19);
    this._logs.push(`${stamp} ${text}`);
    if (this._logs.length > MAX_LOG_LINES) {
      this._logs.splice(0, this._logs.length - MAX_LOG_LINES);
    }
    console.log(`[engine] ${text}`);
  }

  async health() {
    const config = this._getConfig();
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), HEALTH_TIMEOUT_MS);
    try {
      const response = await fetch(`${engineBaseUrl(config)}/api/health`, { signal: controller.signal });
      if (!response.ok) {
        return { reachable: false, error: `HTTP ${response.status}` };
      }
      const data = await response.json();
      return { reachable: true, data };
    } catch (error) {
      return { reachable: false, error: error.name === "AbortError" ? "连接超时" : error.message };
    } finally {
      clearTimeout(timer);
    }
  }

  /** 解析可用的 python 解释器路径。 */
  _resolvePython() {
    const config = this._getConfig();
    if (config.enginePython) {
      if (!existsSync(config.enginePython)) {
        throw new Error(`配置的解释器不存在: ${config.enginePython}`);
      }
      return config.enginePython;
    }
    const local = join(SERVER_ROOT, ".venv", "Scripts", "python.exe");
    if (existsSync(local)) {
      return local;
    }
    return process.platform === "win32" ? "python" : "python3";
  }

  /** 引擎不可达时尝试拉起；已在运行则直接返回。 */
  async ensureStarted({ force = false } = {}) {
    const current = await this.health();
    if (current.reachable && !force) {
      this._external = this._child === null;
      return { started: false, reachable: true };
    }
    if (!this._getConfig().autoStartEngine && !force) {
      return { started: false, reachable: current.reachable, reason: "自动启动已关闭", error: current.error };
    }
    if (this._starting) {
      return { started: false, reachable: false, reason: "正在启动中" };
    }
    this._starting = true;
    try {
      if (this._child) {
        await this.stop({ silent: true });
      }
      const python = this._resolvePython();
      const config = this._getConfig();
      const args = [
        "-u",
        "-m",
        "musicsplit_server",
        "--host",
        "0.0.0.0",
        "--port",
        String(config.enginePort),
      ];
      this._log(`启动引擎: ${python} ${args.join(" ")}`);
      const child = spawn(python, args, {
        cwd: SERVER_ROOT,
        env: {
          ...process.env,
          PYTHONIOENCODING: "utf-8",
          PYTHONUTF8: "1",
          PYTHONUNBUFFERED: "1",
          MUSICSPLIT_PORT: String(config.enginePort),
          MUSICSPLIT_SERVICE_NAME: config.serviceName,
          MUSICSPLIT_DISCOVERY_PORT: String(config.discoveryPort),
          // 存在 auth.json 时启用 Token 鉴权与任务隔离
          ...(existsSync(join(NODE_ROOT, "data", "auth.json"))
            ? { MUSICSPLIT_AUTH_FILE: join(NODE_ROOT, "data", "auth.json") }
            : {}),
        },
        windowsHide: true,
        stdio: ["ignore", "pipe", "pipe"],
      });
      this._child = child;
      this._external = false;
      child.stdout?.on("data", (chunk) => this._log(chunk.toString("utf8")));
      child.stderr?.on("data", (chunk) => this._log(chunk.toString("utf8")));
      child.on("exit", (code, signal) => {
        this._log(`引擎进程退出 code=${code} signal=${signal ?? ""}`);
        if (this._child === child) {
          this._child = null;
        }
      });
      child.on("error", (error) => {
        this._lastError = `引擎启动失败: ${error.message}`;
        this._log(this._lastError);
        if (this._child === child) {
          this._child = null;
        }
      });

      const deadline = Date.now() + 40_000;
      while (Date.now() < deadline) {
        const probe = await this.health();
        if (probe.reachable) {
          this._lastError = "";
          this._onConfigChange?.();
          return { started: true, reachable: true };
        }
        if (this._child === null) {
          break;
        }
        await delay(500);
      }
      this._lastError = "引擎在 40 秒内未就绪，请查看日志。";
      return { started: true, reachable: false, error: this._lastError };
    } catch (error) {
      this._lastError = error.message;
      this._log(`拉起引擎失败: ${error.message}`);
      return { started: false, reachable: false, error: error.message };
    } finally {
      this._starting = false;
    }
  }

  async stop({ silent = false } = {}) {
    const child = this._child;
    if (!child) {
      if (!silent) {
        this._log("没有由网关托管的引擎进程需要停止。");
      }
      return { stopped: false };
    }
    this._stopping = true;
    try {
      await new Promise((resolve) => {
        const timer = setTimeout(() => {
          this._log("引擎未在 8 秒内退出，强制结束。");
          try {
            child.kill("SIGKILL");
          } catch (error) {
            this._log(`强制结束失败: ${error.message}`);
          }
          resolve();
        }, 8000);
        child.once("exit", () => {
          clearTimeout(timer);
          resolve();
        });
        try {
          child.kill(process.platform === "win32" ? undefined : "SIGTERM");
        } catch (error) {
          clearTimeout(timer);
          this._log(`发送结束信号失败: ${error.message}`);
          resolve();
        }
      });
      this._child = null;
      return { stopped: true };
    } finally {
      this._stopping = false;
    }
  }

  async restart() {
    await this.stop({ silent: true });
    await delay(500);
    return this.ensureStarted({ force: true });
  }

  dispose() {
    if (this._child) {
      try {
        this._child.kill("SIGKILL");
      } catch {
        // 进程可能已退出，忽略
      }
      this._child = null;
    }
  }
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}