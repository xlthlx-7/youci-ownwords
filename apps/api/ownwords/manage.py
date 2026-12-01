import argparse
from alembic.config import Config
from alembic import command
from ownwords.config import ROOT


def migrate():
    config = Config(str(ROOT / 'apps/api/alembic.ini'))
    command.upgrade(config, 'head')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['migrate'])
    parser.parse_args()
    migrate()
    print('数据库迁移完成。')

if __name__ == '__main__':
    main()
