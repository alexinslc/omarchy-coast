#!/usr/bin/env node
// Run the Omarchy plugin marketplace security baseline against this checkout.
// Same scanner as validate-submission.yml ("Run automated security baseline").
// Clones HANCORE-linux/omarchy-plugin-marketplace at a pinned commit.

import { execFileSync } from "node:child_process";
import { lstat, mkdir, readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const MARKETPLACE_REPO = "https://github.com/HANCORE-linux/omarchy-plugin-marketplace.git";
const MARKETPLACE_SHA = "c07ec9ef2b03ef4d8ef9782f7222ce882242b781";
const ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const CACHE = join(ROOT, ".cache", "omarchy-plugin-marketplace", MARKETPLACE_SHA);

function git(args, options = {}) {
  return execFileSync("git", args, {
    cwd: options.cwd || ROOT,
    encoding: "utf8",
    stdio: options.stdio || ["ignore", "pipe", "pipe"],
  }).trim();
}

async function ensureMarketplaceScanner() {
  const marker = join(CACHE, ".git");
  try {
    await lstat(marker);
    const head = git(["rev-parse", "HEAD"], { cwd: CACHE });
    if (head === MARKETPLACE_SHA) return;
  } catch {
    // Cache miss.
  }
  await mkdir(dirname(CACHE), { recursive: true });
  git(["clone", "--filter=blob:none", "--sparse", MARKETPLACE_REPO, CACHE]);
  git(["sparse-checkout", "set", "scripts"], { cwd: CACHE });
  git(["fetch", "--depth", "1", "origin", MARKETPLACE_SHA], { cwd: CACHE });
  git(["checkout", "--detach", MARKETPLACE_SHA], { cwd: CACHE });
}

function listedFiles() {
  const tracked = git(["ls-files", "-z"]).split("\0").filter(Boolean);
  const extra = git(["ls-files", "-z", "--others", "--exclude-standard"])
    .split("\0")
    .filter(Boolean);
  return [...new Set([...tracked, ...extra])].sort();
}

async function localSnapshot(isSecurityScanPath) {
  const repoUrl = git(["remote", "get-url", "origin"]).replace(/\.git$/, "");
  const commitSha = git(["rev-parse", "HEAD"]);
  const repository = repoUrl.replace(/^https:\/\/github\.com\//, "");
  const files = [];
  for (const path of listedFiles()) {
    const st = await lstat(join(ROOT, path));
    if (st.isSymbolicLink() || st.isDirectory()) continue;
    const mode = (st.mode & 0o111) ? "100755" : "100644";
    const forced = path === "BarWidget.qml" || path === "manifest.json";
    if (!isSecurityScanPath(path) && mode !== "100755" && !forced && path.includes(".")) {
      continue;
    }
    const buf = await readFile(join(ROOT, path));
    const binary = buf.includes(0);
    files.push(binary
      ? { path, mode, binary: true, format: "binary", size: buf.length }
      : { path, content: buf.toString("utf8"), mode });
  }
  return { repository, repoUrl, commitSha, files };
}

function printResult(result) {
  console.log(`Marketplace security baseline v${result.baselineVersion} (${result.outcome})`);
  console.log(`commit ${result.commitSha.slice(0, 7)}  disposition ${result.disposition}`);
  console.log("");
  if (result.findings?.length) {
    console.log("Findings:");
    for (const finding of result.findings) {
      console.log(`  ${finding.ruleId}: ${finding.title}`);
      for (const item of finding.evidence || []) {
        console.log(`    ${item.path}:${item.line}  ${item.snippet}`);
      }
    }
    console.log("");
  }
  if (result.capabilities?.length) {
    console.log("Capabilities (marketplace review, not an automatic fail):");
    for (const item of result.capabilities) {
      console.log(`  ${item.id}: ${item.title}`);
      for (const ev of (item.evidence || []).slice(0, 3)) {
        console.log(`    ${ev.path}:${ev.line}  ${ev.snippet}`);
      }
    }
    console.log("");
  }
  if (result.outcome === "passed") {
    console.log("No action required.");
  } else if (result.outcome === "review-required") {
    console.log("Same result as the marketplace bot: a maintainer must review these capabilities.");
  } else {
    console.log("Same result as the marketplace bot: fix these before submitting.");
  }
}

async function main() {
  await ensureMarketplaceScanner();
  const scannerRoot = pathToFileURL(join(CACHE, "scripts")).href;
  const { isSecurityScanPath } = await import(`${scannerRoot}/security-baseline-scope.mjs`);
  const { buildSecurityBaseline } = await import(`${scannerRoot}/security-baseline-analysis.mjs`);
  const snapshot = await localSnapshot(isSecurityScanPath);
  const result = buildSecurityBaseline(snapshot);
  printResult(result);
  if (result.outcome === "needs-fixes") process.exit(1);
}

main().catch((error) => {
  console.error(error.stack || error.message || error);
  process.exit(2);
});
