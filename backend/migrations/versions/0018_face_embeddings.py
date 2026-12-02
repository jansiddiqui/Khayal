"""family face recognition: face_enabled opt-in and face_embeddings (face-recognition)

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-02 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0018'
down_revision: Union[str, None] = '0017'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('face_enabled', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_table(
        'face_embeddings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('patient_id', sa.Integer(), nullable=False),
        sa.Column('member_id', sa.Integer(), nullable=False),
        sa.Column('photo', sa.String(length=64), nullable=False),
        sa.Column('model', sa.String(length=80), nullable=False),
        sa.Column('vector', sa.LargeBinary(), nullable=False),
        sa.Column('quality', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['member_id'], ['family_members.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['patient_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('face_embeddings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_face_embeddings_member_id'), ['member_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_face_embeddings_patient_id'), ['patient_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('face_embeddings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_face_embeddings_patient_id'))
        batch_op.drop_index(batch_op.f('ix_face_embeddings_member_id'))
    op.drop_table('face_embeddings')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('face_enabled')
