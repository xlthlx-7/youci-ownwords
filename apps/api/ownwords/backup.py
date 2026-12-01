import json
from pathlib import Path
import shutil
import sqlite3
from datetime import datetime, timezone
from sqlalchemy.engine import make_url
from ownwords.config import get_settings


def backup(settings):
    db_path = Path(make_url(settings.db_url).database).resolve()
    if not db_path.is_file():
        raise RuntimeError('数据库不存在，请先启动应用并执行迁移。')
    target = settings.storage_root / 'backups' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    target.mkdir(parents=True)
    try:
        with sqlite3.connect(f'file:{db_path}?mode=ro', uri=True) as source, sqlite3.connect(target / 'ownwords.sqlite3') as dest:
            source.backup(dest)
            keys = [row[0] for row in dest.execute('SELECT storage_key FROM audio_assets')]
        for key in keys:
            source_file = (settings.storage_root / key).resolve()
            if not source_file.is_relative_to(settings.storage_root.resolve() / 'audio') or not source_file.is_file():
                raise RuntimeError('有音频文件缺失或路径无效，备份未完成。')
            (target / key).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_file, target / key)
        (target / 'manifest.json').write_text(json.dumps({'schema': 1, 'audio_count': len(keys), 'created_at': datetime.now(timezone.utc).isoformat()}, indent=2))
        return target
    except BaseException:
        shutil.rmtree(target)
        raise

if __name__ == '__main__':
    print(backup(get_settings()))
