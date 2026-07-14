#!/usr/bin/env node
"use strict";

const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..");
const source = fs.readFileSync(path.join(root, "web/static/upi.js"), "utf8");
const html = fs.readFileSync(path.join(root, "web/static/index.html"), "utf8");

new Function(source);

const domBlock = source.match(/const dom = \{([\s\S]*?)\n  \};/);
if (!domBlock) throw new Error("không tìm thấy const dom");

const declared = new Map();
for (const match of domBlock[1].matchAll(/^\s*([A-Za-z_$][\w$]*):\s*\$\('([^']+)'\)/gm)) {
  declared.set(match[1], match[2]);
}
const used = new Set([...source.matchAll(/\bdom\.([A-Za-z_$][\w$]*)/g)].map((m) => m[1]));
const missingBindings = [...used].filter((key) => !declared.has(key));
if (missingBindings.length) {
  throw new Error(`dom binding thiếu: ${missingBindings.join(", ")}`);
}

const missingIds = [...declared.entries()]
  .filter(([, id]) => !html.includes(`id="${id}"`))
  .map(([key, id]) => `${key}#${id}`);
if (missingIds.length) {
  throw new Error(`HTML id thiếu: ${missingIds.join(", ")}`);
}

console.log(`frontend merge OK: ${declared.size} UPI DOM bindings`);
