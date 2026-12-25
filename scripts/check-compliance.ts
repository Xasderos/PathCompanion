// Red de seguridad contra descuidos, no una prueba de cumplimiento: ver docs/COMPLIANCE.md.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const allowedImports = new Set(["node:sqlite", "node:crypto", "node:fs", "node:path"]);

const forbidden: [RegExp, string][] = [
  [/poesessid|document\.cookie/i, "cookies de sesión"],
  [/\/api\/trade|\/character-window\//i, "endpoint interno de GGG"],
  [/\/proc\/|ptrace|process_vm_|ReadProcessMemory|WriteProcessMemory|LD_PRELOAD/i, "acceso a procesos o memoria"],
  [/uinput|xdotool|ydotool|\bwtype\b|SendInput|robotjs|nut-js/i, "entrada sintética"],
  [/Client\.txt|\.ggpk|steamapps/i, "archivos del juego"],
  [/\bfetch\b|\bWebSocket\b|\bEventSource\b|XMLHttpRequest/, "acceso a red (bloqueado en fase 0)"],
  [/\beval\s*\(|\bnew Function\b|\brequire\b|getBuiltinModule|process\.binding/, "carga dinámica de código"],
];

export function checkSource(source: string): string[] {
  const problems = forbidden.filter(([re]) => re.test(source)).map(([, why]) => why);
  const imports = /\b(?:from|import)\s*\(?\s*(["'`])([^"'`]+)\1/g;
  for (const match of source.matchAll(imports)) {
    const name = match[2];
    if (!name.startsWith(".") && !allowedImports.has(name)) problems.push(`módulo no autorizado: ${name}`);
  }
  if (/\bimport\s*\(\s*(?!["'])/.test(source)) problems.push("import dinámico no literal");
  return problems;
}

export function checkPackage(json: string): string[] {
  const pkg = JSON.parse(json);
  return ["dependencies", "devDependencies", "optionalDependencies", "peerDependencies"]
    .filter((key) => Object.keys(pkg[key] ?? {}).length > 0)
    .map((key) => `package.json: ${key} no autorizadas`);
}

if (import.meta.main) {
  const root = join(import.meta.dirname, "..");
  const problems = checkPackage(readFileSync(join(root, "package.json"), "utf8"));
  // Los tests y este script contienen los patrones prohibidos como ejemplos.
  for (const dir of ["src", "db"]) {
    if (!existsSync(join(root, dir))) continue;
    for (const entry of readdirSync(join(root, dir), { recursive: true, withFileTypes: true })) {
      if (!entry.isFile()) continue;
      const file = join(entry.parentPath, entry.name);
      for (const problem of checkSource(readFileSync(file, "utf8"))) problems.push(`${file}: ${problem}`);
    }
  }
  if (problems.length) {
    console.error("Cumplimiento: BLOQUEADO\n" + problems.map((p) => `- ${p}`).join("\n"));
    process.exitCode = 1;
  } else {
    console.log("Cumplimiento: sin patrones prohibidos");
  }
}
