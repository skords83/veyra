"""Local interactive recovery, never a public registration endpoint."""
import argparse
import getpass

from .auth import set_password
from .db import Database


def main():
    parser = argparse.ArgumentParser(description='Veyra-Administratorkonto lokal verwalten')
    parser.add_argument('action', choices=['init', 'reset'])
    args = parser.parse_args()
    username = input('Benutzername: ')
    password = getpass.getpass('Neues Passwort (mindestens 15 Zeichen): ')
    if password != getpass.getpass('Passwort wiederholen: '):
        parser.exit(1, 'Passwörter stimmen nicht überein.\n')
    database = Database.from_env()
    database.migrate()
    try:
        set_password(database, username, password, initialize=args.action == 'init')
    except ValueError as error:
        parser.exit(1, f'{error}\n')
    print('Administratorkonto gespeichert. Alle bisherigen Sitzungen sind widerrufen.')


if __name__ == '__main__':
    main()
