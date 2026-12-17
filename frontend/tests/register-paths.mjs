import { register } from "node:module";
import { pathToFileURL } from "node:url";

const loaderSource = `
import { existsSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const srcRoot = ${JSON.stringify(new URL("../src/", import.meta.url).pathname)};

export async function resolve(specifier, context, nextResolve) {
  let candidate = specifier;
  if (specifier.startsWith("@/")) {
    const rel = specifier.slice(2);
    const basePath = path.resolve(decodeURIComponent(srcRoot.replace(/^\\/([A-Za-z]:)/, "$1")), rel);
    for (const ext of ["", ".ts", ".tsx", "/index.ts", "/index.tsx"]) {
      if (existsSync(basePath + ext)) {
        return nextResolve(pathToFileURL(basePath + ext).href, context);
      }
    }
  }
  return nextResolve(candidate, context);
}
`;

register(
  `data:text/javascript;base64,${Buffer.from(loaderSource).toString("base64")}`,
  pathToFileURL(import.meta.url)
);
