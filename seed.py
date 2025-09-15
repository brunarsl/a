from app import create_app
from models import db, Room, User
app = create_app()
with app.app_context():
    db.create_all()
    existing = Room.query.count()
    if existing == 0:
        for i in range(1, 12):
            r = Room(number=str(i), room_type="Standard", is_clean=True)
            db.session.add(r)
        db.session.commit()
        print("11 quartos criados.")
    else:
        print(f"{existing} quartos já existem.")
    if User.query.count() == 0:
        u = User(username="admin")
        u.set_password("admin123")
        db.session.add(u)
        db.session.commit()
        print("Usuário admin criado (admin/admin123)")
