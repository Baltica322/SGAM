import os
import sys

import django


def main() -> None:
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'SGAM.settings')
    django.setup()

    from django.contrib.auth import get_user_model
    from django.core.management import call_command

    call_command('migrate', interactive=False)

    user_model = get_user_model()
    if not user_model.objects.filter(username='sgam_demo_historial').exists():
        call_command('loaddata', 'test/datos_demo.json')

    demo_user = os.getenv('DEMO_USERNAME', '').strip()
    demo_pass = os.getenv('DEMO_PASSWORD', '')
    if demo_user and demo_pass:
        user, _ = user_model.objects.get_or_create(
            username=demo_user,
            defaults={
                'is_active': True,
                'is_staff': False,
                'is_superuser': False,
            },
        )
        user.is_active = True
        user.is_staff = False
        user.is_superuser = False
        user.set_password(demo_pass)
        user.save()

    port = os.getenv('PORT', '8080')
    cmd = [
        sys.executable,
        '-m',
        'gunicorn',
        'SGAM.wsgi:application',
        '--bind',
        f'0.0.0.0:{port}',
        '--workers',
        '2',
        '--threads',
        '4',
        '--timeout',
        '120',
    ]
    os.execvp(cmd[0], cmd)


if __name__ == '__main__':
    main()
