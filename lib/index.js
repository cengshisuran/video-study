import { readFile } from "node:fs/promises";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

export const name = "video-study";
export const inject = ["skills"];

export async function apply(ctx) {
  const path = fileURLToPath(new URL("../SKILL.md", import.meta.url));
  const raw = await readFile(path, "utf8");
  const match = raw.match(/^---\r?\nname: video-study\r?\ndescription: ([^\r\n]+)\r?\n---\r?\n/);
  if (!match) throw new Error("video-study: SKILL.md 缺少名称或描述");

  ctx.skills.register({
    name,
    source: "bundled",
    description: match[1],
    content: raw.slice(match[0].length).trim(),
    path,
    resourceBase: { kind: "directory", path: dirname(path).replaceAll("\\", "/") },
  });
}
