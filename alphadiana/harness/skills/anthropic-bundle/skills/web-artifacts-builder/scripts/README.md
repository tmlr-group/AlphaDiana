<!-- Diana repository directory guide -->

# Web artifact starter and bundler

The scripts initialize and bundle web artifacts. The archive supplies the UI
components used by the starter. This is part of the vendored Anthropic skill
bundle.

## Contents and responsibilities

| Entry | Responsibility |
| --- | --- |
| [`bundle-artifact.sh`](bundle-artifact.sh) | Install Parcel/html-inline dependencies, replace dist/ and bundle.html, and emit one HTML artifact from index.html. |
| [`init-artifact.sh`](init-artifact.sh) | Create a named React/TypeScript Vite project, install Tailwind/shadcn dependencies, and unpack bundled UI components. |
| [`shadcn-components.tar.gz`](shadcn-components.tar.gz) | UI components extracted into the new project src/ directory by init-artifact.sh. |

## Run from an output workspace

Initialization requires Node.js and npm. It rejects Node versions below 18 and
installs pnpm globally if absent. Bundling requires pnpm and a project root
containing `package.json` and `index.html`. Both scripts install network packages.

```bash
scripts_dir=/absolute/path/to/web-artifacts-builder/scripts
bash "$scripts_dir/init-artifact.sh" my-artifact
cd my-artifact
bash "$scripts_dir/bundle-artifact.sh"
```

Parent guide: [Web artifact skill](../README.md).
