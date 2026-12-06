"""Invite-only accounts, revocable sessions and shared AI budget ledger."""
from alembic import op
import sqlalchemy as sa
revision='0008_accounts'
down_revision='0007_practice_records'
branch_labels=None
depends_on=None

def upgrade():
 op.create_table('accounts',sa.Column('id',sa.String(36),primary_key=True),sa.Column('owner_id',sa.String(36),sa.ForeignKey('owners.id'),nullable=False,unique=True),sa.Column('username',sa.String(32),nullable=False,unique=True),sa.Column('password_hash',sa.String(512),nullable=False),sa.Column('is_admin',sa.Boolean(),nullable=False),sa.Column('active',sa.Boolean(),nullable=False),sa.Column('daily_limit',sa.Integer(),nullable=False),sa.Column('created_at',sa.Integer(),nullable=False))
 op.create_table('login_sessions',sa.Column('token_hash',sa.String(64),primary_key=True),sa.Column('account_id',sa.String(36),sa.ForeignKey('accounts.id'),nullable=False),sa.Column('expires_at',sa.Integer(),nullable=False),sa.Column('created_at',sa.Integer(),nullable=False))
 op.create_index('ix_login_sessions_account_id','login_sessions',['account_id'])
 op.create_table('registration_invites',sa.Column('id',sa.String(36),primary_key=True),sa.Column('token_hash',sa.String(64),unique=True,nullable=False),sa.Column('is_admin',sa.Boolean(),nullable=False),sa.Column('bind_owner_id',sa.String(36),sa.ForeignKey('owners.id'),nullable=True),sa.Column('expires_at',sa.Integer(),nullable=False),sa.Column('used_at',sa.Integer(),nullable=True),sa.Column('used_by',sa.String(36),sa.ForeignKey('accounts.id'),nullable=True),sa.Column('revoked',sa.Boolean(),nullable=False),sa.Column('created_at',sa.Integer(),nullable=False))
 op.create_table('password_resets',sa.Column('token_hash',sa.String(64),primary_key=True),sa.Column('account_id',sa.String(36),sa.ForeignKey('accounts.id'),nullable=False),sa.Column('expires_at',sa.Integer(),nullable=False),sa.Column('used',sa.Boolean(),nullable=False))
 op.create_table('usage_days',sa.Column('scope',sa.String(40),primary_key=True),sa.Column('day',sa.String(10),primary_key=True),sa.Column('calls',sa.Integer(),nullable=False),sa.Column('tokens',sa.Integer(),nullable=False))
 op.create_table('text_usage',sa.Column('id',sa.String(36),primary_key=True),sa.Column('owner_id',sa.String(36),sa.ForeignKey('owners.id'),nullable=False),sa.Column('day',sa.String(10),nullable=False),sa.Column('reserved',sa.Integer(),nullable=False),sa.Column('charged',sa.Integer(),nullable=False),sa.Column('status',sa.String(16),nullable=False),sa.Column('created_at',sa.Integer(),nullable=False))
 op.create_index('ix_text_usage_owner_id','text_usage',['owner_id'])

def downgrade():
 for name in ['text_usage','usage_days','password_resets','registration_invites','login_sessions','accounts']:op.drop_table(name)
