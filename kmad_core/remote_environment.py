"""Fixed Tunnel-parent credentials excluded from the Core child environment."""
import os

PARENT_CREDENTIALS = ('OPENAI_API_KEY', 'CONTROL_PLANE_API_KEY', 'OPENAI_ADMIN_KEY')


def clear_parent_credentials():
    for name in PARENT_CREDENTIALS:
        os.environ.pop(name, None)
