# ecom

## Local database options

SQLite is the default for everyday development. For MySQL-specific full-text and row-locking coverage, run `docker compose -f docker-compose.dev.yml up -d` and set `DATABASE_URL=mysql://shivaniarts:shivaniarts@127.0.0.1:3306/shivaniarts` in `.env`. Docker is for local development only; production uses PythonAnywhere MySQL. See [PythonAnywhere deployment](docs/deployment_pythonanywhere.md) for cache, static-file, and scheduled-task setup.
