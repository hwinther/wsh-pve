#!/usr/bin/env node
/**
 * Generate docs/src/data/packages.json from the Debian repository Packages
 * file (preferred) or WSH changelog patches in submodules/ (fallback).
 *
 * Each package links to its GitHub release. Release tags are formed as
 * `<releaseName>-<version>` with the first `+` replaced by `-`, matching the
 * tag created by .github/workflows/build-deb.yml.
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.join(__dirname, "..");

const REPO_URL = "https://github.com/hwinther/wsh-pve";

// `name` is the Debian package name (as published in the repo); `releaseName`
// is the value used as the build input / release tag prefix, which differs for
// the qemu package (built as `pve-qemu`, published as `pve-qemu-kvm`) and the storage
// library (built as `pve-storage`, published as `libpve-storage-perl`).
const PACKAGE_DEFS = [
  {
    name: "pve-manager",
    releaseName: "pve-manager",
    patch: "pve-manager.changelog.patch",
  },
  {
    name: "qemu-server",
    releaseName: "qemu-server",
    patch: "qemu-server.changelog.patch",
  },
  {
    name: "pve-qemu-kvm",
    releaseName: "pve-qemu",
    patch: "pve-qemu.changelog.patch",
  },
  {
    name: "libpve-storage-perl",
    releaseName: "pve-storage",
    patch: "pve-storage.changelog.patch",
  },
  // Optional, built by wsh-lab.yml from e2e/sparc: no changelog patch (its version comes from git),
  // but its release tags have the same form, wsh-lab-<version>.
  {
    name: "wsh-lab",
    releaseName: "wsh-lab",
    patch: null,
  },
  // Optional, built by wsh-openglide.yml (OpenGLide, the host Glide library of the 3dfx pass-through):
  // its version comes from git too, its release tags are wsh-openglide-<version>.
  {
    name: "wsh-openglide",
    releaseName: "wsh-openglide",
    patch: null,
  },
  // Optional, built by wsh-qemu-rdp.yml (qemu-rdp, the RDP server for the D-Bus display): its
  // version comes from git too, its release tags are wsh-qemu-rdp-<version>.
  {
    name: "wsh-qemu-rdp",
    releaseName: "wsh-qemu-rdp",
    patch: null,
  },
  // Optional, built by wsh-gst-qemu-dbus.yml (the GStreamer sources and input bridge for the D-Bus
  // display): its version comes from git too, its release tags are wsh-gst-qemu-dbus-<version>.
  {
    name: "wsh-gst-qemu-dbus",
    releaseName: "wsh-gst-qemu-dbus",
    patch: null,
  },
  // Optional, built by wsh-streaming.yml (the API of a node's Streaming panel): its version comes
  // from git too, its release tags are wsh-streaming-<version>.
  {
    name: "wsh-streaming",
    releaseName: "wsh-streaming",
    patch: null,
  },
  // Optional, built by wsh-wolf.yml (Wolf, the Moonlight server, for a node's streaming container):
  // its version comes from git and Wolf's pin, its release tags are wsh-wolf-<version>.
  {
    name: "wsh-wolf",
    releaseName: "wsh-wolf",
    patch: null,
  },
  // Optional, built by wsh-retronet.yml (the node's side of the retro net gateway): its version
  // comes from git too, its release tags are wsh-retronet-<version>.
  {
    name: "wsh-retronet",
    releaseName: "wsh-retronet",
    patch: null,
  },
];

function parsePackagesFile(filePath) {
  const content = fs.readFileSync(filePath, "utf8");
  const versions = {};

  for (const block of content.split(/\r?\n\r?\n/)) {
    const nameMatch = block.match(/^Package: (.+)$/m);
    const versionMatch = block.match(/^Version: (.+)$/m);
    const archMatch = block.match(/^Architecture: (.+)$/m);

    if (!nameMatch || !versionMatch) {
      continue;
    }

    versions[nameMatch[1].trim()] = {
      version: versionMatch[1].trim(),
      architecture: archMatch?.[1].trim() ?? "amd64",
    };
  }

  return versions;
}

function latestWshVersionFromPatch(patchPath, packageName) {
  if (!fs.existsSync(patchPath)) {
    return null;
  }

  for (const rawLine of fs.readFileSync(patchPath, "utf8").split("\n")) {
    if (!rawLine.startsWith("+") || rawLine.startsWith("+++")) {
      continue;
    }

    const match = rawLine.slice(1).match(/^(\S+) \(([^)]+)\)/);
    if (match && match[1] === packageName && match[2].includes("+wsh")) {
      return match[2];
    }
  }

  return null;
}

function releaseInfo(releaseName, version) {
  if (!version || version === "unknown") {
    return { releaseTag: null, releaseUrl: null };
  }

  const releaseTag = `${releaseName}-${version.replace("+", "-")}`;
  return { releaseTag, releaseUrl: `${REPO_URL}/releases/tag/${releaseTag}` };
}

function main() {
  const packagesFile = process.argv[2];
  let source = "changelog";
  let repoVersions = {};

  if (packagesFile && fs.existsSync(packagesFile)) {
    repoVersions = parsePackagesFile(packagesFile);
    source = "repo";
  }

  const packages = PACKAGE_DEFS.map(({ name, releaseName, patch }) => {
    const repo = repoVersions[name];
    const patchVersion = patch
      ? latestWshVersionFromPatch(path.join(root, "submodules", patch), name)
      : null;
    const version = repo?.version ?? patchVersion ?? "unknown";

    return {
      name,
      version,
      architecture:
        repo?.architecture ?? (["pve-manager", "libpve-storage-perl", "wsh-lab", "wsh-streaming", "wsh-retronet"].includes(name) ? "all" : "amd64"),
      suite: "stable",
      ...releaseInfo(releaseName, version),
    };
  });

  const output = {
    generatedAt: new Date().toISOString(),
    source,
    releasesUrl: `${REPO_URL}/releases`,
    packages,
  };

  const outPath = path.join(root, "docs", "src", "data", "packages.json");
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, `${JSON.stringify(output, null, 2)}\n`);

  console.log(`Wrote ${outPath} (source: ${source})`);
  for (const pkg of packages) {
    console.log(`  ${pkg.name}: ${pkg.version} -> ${pkg.releaseTag ?? "(no release)"}`);
  }
}

main();
