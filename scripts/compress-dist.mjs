// Store a gzip copy beside every text asset, so the server never compresses per request.
import { readdir, readFile, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { constants, gzipSync } from "node:zlib";

const TEXT_ASSET = /\.(?:html|css|js|json|svg|txt|xml|webmanifest)$/;

async function compress(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) await compress(path);
    else if (TEXT_ASSET.test(entry.name))
      await writeFile(
        path + ".gz",
        gzipSync(await readFile(path), { level: constants.Z_BEST_COMPRESSION }),
      );
  }
}

// fileURLToPath also handles Windows drives, spaces and non-ASCII folders.
const dist = fileURLToPath(new URL("../dist", import.meta.url));
await compress(resolve(process.argv[2] ?? dist));
