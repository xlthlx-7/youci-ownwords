import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';
export const root = fileURLToPath(new URL('../', import.meta.url));
export const env = {...process.env, npm_config_cache: resolve(root, '.cache/npm'), UV_CACHE_DIR: resolve(root, '.cache/uv'), UV_PYTHON_INSTALL_DIR: resolve(root, '.cache/python')};
