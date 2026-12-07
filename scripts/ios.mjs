import { spawnSync } from 'node:child_process';
import { readdirSync, rmSync } from 'node:fs';
import { join } from 'node:path';
import { env, root } from './env.mjs';

const command = process.argv[2];
const webDir = join(root, '.cache/ios-web');
const apiOrigin = new URL(process.env.VITE_OWNWORDS_API_URL || 'https://121.43.242.50');
if (apiOrigin.protocol !== 'https:' || apiOrigin.username || apiOrigin.password || apiOrigin.pathname !== '/' || apiOrigin.search || apiOrigin.hash) {
  throw new Error('VITE_OWNWORDS_API_URL must be a trusted HTTPS origin, such as https://121.43.242.50.');
}

function run(executable, args) {
  const result = spawnSync(executable, args, {
    cwd: root,
    env: { ...env, VITE_OWNWORDS_API_URL: apiOrigin.origin },
    stdio: 'inherit',
  });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}

function sync() {
  run('npm', ['run', 'build', '--workspace', 'apps/web', '--', '--outDir', webDir, '--emptyOutDir']);
  for (const entry of readdirSync(webDir)) {
    if (entry === 'intro' || entry.startsWith('prototype-')) {
      rmSync(join(webDir, entry), { recursive: true, force: true });
    }
  }
  run(join(root, 'node_modules/.bin/cap'), ['sync', 'ios']);
}

switch (command) {
  case 'sync':
    sync();
    break;
  case 'open':
    run('open', [join(root, 'ios/App/App.xcodeproj')]);
    break;
  case 'build':
    sync();
    run('xcodebuild', [
      '-project', 'ios/App/App.xcodeproj', '-scheme', 'App',
      '-configuration', 'Debug', '-destination', 'generic/platform=iOS',
      '-derivedDataPath', '.cache/xcode-derived', 'CODE_SIGNING_ALLOWED=NO', 'build',
    ]);
    break;
  default:
    throw new Error('Expected sync, open or build.');
}
