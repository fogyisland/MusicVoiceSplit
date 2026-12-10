/**
 * MusicSplit 访问令牌管理（商业部署用）。
 *
 * 在 nodejs/ 目录下执行：
 *   node scripts/auth-user.mjs add <用户名>       # 新增用户，打印生成的 token
 *   node scripts/auth-user.mjs remove <用户名>    # 删除用户
 *   node scripts/auth-user.mjs list               # 列出用户（token 打码）
 *
 * 文件位置：nodejs/data/auth.json；存在该文件时网关会自动让引擎开启鉴权
 * 并按用户隔离任务。删除/添加后立即生效（引擎热加载，无需重启）。
 */

import { readFileSync, existsSync, writeFileSync, mkdirSync } from "node:fs";
import { randomBytes } from "node:crypto";
import { join, dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const NODE_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const AUTH_PATH = join(NODE_ROOT, "data", "auth.json");

function load() {
  if (!existsSync(AUTH_PATH)) return { tokens: [] };
  try {
    const parsed = JSON.parse(readFileSync(AUTH_PATH, "utf8"));
    if (parsed && Array.isArray(parsed.tokens)) return parsed;
    console.error("[auth] auth.json 格式不正确（缺少 tokens 数组）");
    process.exit(1);
  } catch (error) {
    console.error(`[auth] 读取 auth.json 失败: ${error.message}`);
    process.exit(1);
  }
}

function save(data) {
  mkdirSync(dirname(AUTH_PATH), { recursive: true });
  writeFileSync(AUTH_PATH, JSON.stringify({ ...data, updated: Date.now() }, null, 2), "utf8");
}

function mask(token) {
  return token.length > 12 ? `${token.slice(0, 8)}…${token.slice(-4)}` : "****";
}

const [action, name] = process.argv.slice(2);
const data = load();

switch (action) {
  case "add": {
    if (!name) {
      console.error("用法: node scripts/auth-user.mjs add <用户名>");
      process.exit(1);
    }
    if (data.tokens.some((item) => item.user === name)) {
      console.error(`[auth] 用户 ${name} 已存在，请先 remove。`);
      process.exit(1);
    }
    const token = `msk_${randomBytes(32).toString("base64url")}`;
    data.tokens.push({ user: name, token, created: Date.now() });
    save(data);
    console.log(`[auth] 用户 ${name} 已创建。`);
    console.log(`[auth] 访问令牌（只显示一次，请妥善保存）:\n\n    ${token}\n`);
    break;
  }
  case "remove": {
    if (!name) {
      console.error("用法: node scripts/auth-user.mjs remove <用户名>");
      process.exit(1);
    }
    const before = data.tokens.length;
    data.tokens = data.tokens.filter((item) => item.user !== name);
    save(data);
    console.log(`[auth] 已删除 ${before - data.tokens.length} 个账号（${name}）。其历史任务将不再可见。`);
    break;
  }
  case "list": {
    if (!data.tokens.length) {
      console.log("[auth] 暂无用户。用 add <用户名> 创建第一个。");
      break;
    }
    for (const item of data.tokens) {
      console.log(`  ${item.user.padEnd(16)} ${mask(item.token)}  ${new Date(item.created).toLocaleString()}`);
    }
    break;
  }
  default:
    console.error("用法: node scripts/auth-user.mjs add|remove <用户名> | list");
    console.error(`鉴权文件: ${AUTH_PATH}`);
    process.exit(1);
}
