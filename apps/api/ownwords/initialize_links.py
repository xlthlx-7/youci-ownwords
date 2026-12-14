"""Preview or apply the one-time V3 initialization, separately from Alembic."""

import argparse

from sqlalchemy import func, select, text

from ownwords.config import get_settings
from ownwords.db import make_engine, sessions
from ownwords.link_service import RELEASE, initialize_progress
from ownwords.models import Owner, ProgressInitialization, SceneChunkLink


def run(factory, apply=False, owner_id=None):
    with factory() as db:
        owners = list(db.scalars(select(Owner.id).order_by(Owner.id)))
    if owner_id is not None:
        if owner_id not in owners:
            raise ValueError('账号不存在')
        owners = [owner_id]
    totals = {'initialized': 0, 'skipped': 0, 'pending': 0, 'links': 0}
    for owner in owners:
        with factory.begin() as db:
            if apply:
                db.execute(text('BEGIN IMMEDIATE'))
            if db.get(ProgressInitialization, (owner, RELEASE)):
                totals['skipped'] += 1
                continue
            totals['links'] += db.scalar(
                select(func.count()).select_from(SceneChunkLink).filter_by(owner_id=owner)
            )
            if apply:
                initialize_progress(db, owner)
                totals['initialized'] += 1
            else:
                totals['pending'] += 1
    return totals


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--apply', action='store_true', help='Write the release marker and reset V3 links once'
    )
    parser.add_argument('--owner-id', help='Limit to one owner. Defaults to all owners.')
    args = parser.parse_args()
    engine = make_engine(get_settings())
    try:
        print(run(sessions(engine), args.apply, args.owner_id))
    finally:
        engine.dispose()
