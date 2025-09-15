import os
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "troque_esta_chave_forte")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or         "sqlite:///" + os.path.join(BASE_DIR, "pousada.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
