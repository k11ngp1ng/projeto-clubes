import argparse
from datetime import datetime
from pathlib import Path

from app import create_app
from maintenance import backup_database,run_jobs
from communications import process_queue


def main():
    parser=argparse.ArgumentParser(description='Manutenção do Projeto Clubes')
    parser.add_argument('command',choices=('backup','jobs','deliveries'))
    parser.add_argument('--destination',type=Path)
    parser.add_argument('--club',type=int)
    parser.add_argument('--limit',type=int,default=50)
    args=parser.parse_args()
    app=create_app()
    with app.app_context():
        if args.command=='backup':
            destination=args.destination or Path(app.instance_path)/'backups'/datetime.now().strftime('clubes-%Y%m%d-%H%M%S.sqlite')
            print(backup_database(app.config['DATABASE'],destination))
        elif args.command=='jobs':
            print(run_jobs())
        else:
            print(process_queue(args.club,args.limit))


if __name__=='__main__':
    main()
