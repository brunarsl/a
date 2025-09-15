from flask import Flask, render_template, request, redirect, url_for, jsonify, flash, send_file
from config import Config
from models import db, Guest, Room, Reservation, Tariff, Finance, User
from datetime import datetime, date, timedelta
from dateutil.parser import parse as dtparse
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
import io, pandas as pd

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    db.init_app(app)

    login_manager = LoginManager()
    login_manager.login_view = "login"
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    @app.before_first_request
    def create_tables():
        db.create_all()
        # seed admin default user (troque a senha depois)
        if User.query.count() == 0:
            u = User(username="admin")
            u.set_password("admin123")
            u.is_admin = True
            db.session.add(u)
            db.session.commit()
        # seed rooms if missing
        if Room.query.count() == 0:
            for i in range(1, 12):
                r = Room(number=str(i), room_type="Standard", is_clean=True)
                db.session.add(r)
            db.session.commit()

    # ---------- AUTENTICAÇÃO ----------
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            username = request.form.get("username")
            password = request.form.get("password")
            user = User.query.filter_by(username=username).first()
            if user and user.check_password(password):
                login_user(user)
                flash("Login efetuado.", "success")
                return redirect(url_for("index"))
            flash("Usuário ou senha incorretos.", "warning")
        return render_template("login.html")

    @app.route("/logout")
    @login_required
    def logout():
        logout_user()
        flash("Desconectado.", "info")
        return redirect(url_for("login"))

    # ---------- INÍCIO / DASHBOARD ----------
    @app.route("/")
    @login_required
    def index():
        today = date.today()
        checkins_today = Reservation.query.filter(Reservation.check_in == today, Reservation.status != "Cancelado").all()
        checkouts_today = Reservation.query.filter(Reservation.check_out == today, Reservation.status != "Cancelado").all()
        total_income = db.session.query(db.func.sum(Finance.income)).scalar() or 0.0
        total_expense = db.session.query(db.func.sum(Finance.expense)).scalar() or 0.0
        balance = total_income - total_expense
        return render_template("index.html", checkins_today=checkins_today, checkouts_today=checkouts_today, balance=balance, today=today)

    # ---------- RESERVAS (protegidas) ----------
    @app.route("/reservas")
    @login_required
    def reservations():
        reservations = Reservation.query.order_by(Reservation.check_in.asc()).all()
        guests = Guest.query.all()
        rooms = Room.query.all()
        return render_template("reservations.html", reservations=reservations, guests=guests, rooms=rooms)

    @app.route("/reservas/create", methods=["POST"])
    @login_required
    def create_reservation():
        guest_name = request.form.get("guest_name") or "Hóspede sem nome"
        # create guest quickly if doesn't exist
        guest = Guest(name=guest_name)
        db.session.add(guest)
        db.session.commit()
        room_id = int(request.form.get("room_id"))
        check_in = dtparse(request.form.get("check_in")).date()
        check_out = dtparse(request.form.get("check_out")).date()
        # Validação básica: check_out > check_in
        if check_out <= check_in:
            flash("Data de check-out precisa ser posterior ao check-in.", "warning")
            return redirect(url_for("reservations"))
        # Validar conflito de datas para o quarto
        conflicts = Reservation.query.filter(
            Reservation.room_id == room_id,
            Reservation.status != "Cancelado",
            Reservation.check_in < check_out,
            Reservation.check_out > check_in
        ).count()
        if conflicts > 0:
            flash("Conflito: quarto já reservado nesse intervalo.", "warning")
            return redirect(url_for("reservations"))

        price = float(request.form.get("price") or 0)
        res = Reservation(guest_id=guest.id, room_id=room_id, check_in=check_in, check_out=check_out, price_total=price, status="Reservado")
        db.session.add(res)
        db.session.commit()
        flash("Reserva criada com sucesso.", "success")
        return redirect(url_for("reservations"))

    @app.route("/reservas/<int:res_id>/checkin", methods=["POST"])
    @login_required
    def do_checkin(res_id):
        res = Reservation.query.get_or_404(res_id)
        res.status = "Check-in"
        db.session.commit()
        flash("Check-in registrado.", "success")
        return redirect(request.referrer or url_for("index"))

    @app.route("/reservas/<int:res_id>/checkout", methods=["POST"])
    @login_required
    def do_checkout(res_id):
        res = Reservation.query.get_or_404(res_id)
        res.status = "Check-out"
        room = res.room
        if room:
            room.is_clean = False
        db.session.commit()
        flash("Check-out registrado.", "success")
        return redirect(request.referrer or url_for("index"))

    @app.route("/reservas/<int:res_id>/delete", methods=["POST"])
    @login_required
    def delete_reservation(res_id):
        res = Reservation.query.get_or_404(res_id)
        db.session.delete(res)
        db.session.commit()
        flash("Reserva removida.", "info")
        return redirect(url_for("reservations"))

    # ---------- API para calendário (events)  ----------
    @app.route("/api/reservations")
    @login_required
    def api_reservations():
        res_list = []
        for r in Reservation.query.all():
            res_list.append({
                "id": r.id,
                "title": f"{r.guest.name} - Q{r.room.number}",
                "start": r.check_in.isoformat(),
                "end": (r.check_out).isoformat(),
                "status": r.status
            })
        return jsonify(res_list)

    # Criar reserva via API (seleção no calendário)
    @app.route("/api/reservations/create", methods=["POST"])
    @login_required
    def api_create_reservation():
        data = request.json
        guest_name = data.get("guest_name", "Hóspede")
        room_id = int(data.get("room_id"))
        check_in = dtparse(data.get("start")).date()
        check_out = dtparse(data.get("end")).date()
        if check_out <= check_in:
            return jsonify({"error":"check_out must be after check_in"}), 400
        # validar conflito
        conflicts = Reservation.query.filter(
            Reservation.room_id == room_id,
            Reservation.status != "Cancelado",
            Reservation.check_in < check_out,
            Reservation.check_out > check_in
        ).count()
        if conflicts > 0:
            return jsonify({"error":"Conflito de reserva"}), 409

        guest = Guest(name=guest_name)
        db.session.add(guest)
        db.session.commit()
        res = Reservation(guest_id=guest.id, room_id=room_id, check_in=check_in, check_out=check_out, price_total=0, status="Reservado")
        db.session.add(res)
        db.session.commit()
        return jsonify({"ok": True, "id": res.id})

    # Atualizar reserva via drag/drop (mover/resize)
    @app.route("/api/reservations/<int:res_id>/update", methods=["POST"])
    @login_required
    def api_update_reservation(res_id):
        data = request.json
        start = dtparse(data.get("start")).date()
        end = dtparse(data.get("end")).date()
        room_number = data.get("room_number")  # opcional caso queira trocar quarto
        res = Reservation.query.get_or_404(res_id)
        # validar conflito (exclui a própria reserva)
        room_id = res.room_id
        if room_number:
            r_obj = Room.query.filter_by(number=str(room_number)).first()
            if r_obj:
                room_id = r_obj.id
        conflicts = Reservation.query.filter(
            Reservation.room_id == room_id,
            Reservation.id != res.id,
            Reservation.status != "Cancelado",
            Reservation.check_in < end,
            Reservation.check_out > start
        ).count()
        if conflicts > 0:
            return jsonify({"error":"Conflito de reserva"}), 409
        res.check_in = start
        res.check_out = end
        res.room_id = room_id
        db.session.commit()
        return jsonify({"ok": True})

    # ---------- QUARTOS ----------
    @app.route("/quartos")
    @login_required
    def rooms_view():
        rooms = Room.query.order_by(Room.number).all()
        return render_template("rooms.html", rooms=rooms)

    @app.route("/quartos/<int:room_id>/toggle_clean", methods=["POST"])
    @login_required
    def toggle_clean(room_id):
        room = Room.query.get_or_404(room_id)
        room.is_clean = not room.is_clean
        db.session.commit()
        return redirect(request.referrer or url_for("rooms_view"))

    # ---------- HÓSPEDES ----------
    @app.route("/hospedes")
    @login_required
    def guests_view():
        guests = Guest.query.order_by(Guest.name).all()
        return render_template("guests.html", guests=guests)

    @app.route("/hospedes/create", methods=["POST"])
    @login_required
    def create_guest():
        name = request.form.get("name")
        phone = request.form.get("phone")
        email = request.form.get("email")
        document = request.form.get("document")
        city = request.form.get("city")
        g = Guest(name=name, phone=phone, email=email, document=document, city=city)
        db.session.add(g)
        db.session.commit()
        flash("Hóspede criado.", "success")
        return redirect(url_for("guests_view"))

    # ---------- TARIFÁRIOS ----------
    @app.route("/tarifarios")
    @login_required
    def tariffs_view():
        tariffs = Tariff.query.all()
        return render_template("tariffs.html", tariffs=tariffs)

    @app.route("/tarifarios/create", methods=["POST"])
    @login_required
    def create_tariff():
        room_type = request.form.get("room_type")
        price = float(request.form.get("price") or 0)
        notes = request.form.get("notes")
        t = Tariff(room_type=room_type, price=price, notes=notes)
        db.session.add(t)
        db.session.commit()
        flash("Tarifa criada.", "success")
        return redirect(url_for("tariffs_view"))

    # ---------- FINANCEIRO ----------
    @app.route("/financeiro")
    @login_required
    def finance_view():
        entries = Finance.query.order_by(Finance.date.desc()).all()
        total_income = db.session.query(db.func.sum(Finance.income)).scalar() or 0.0
        total_expense = db.session.query(db.func.sum(Finance.expense)).scalar() or 0.0
        balance = total_income - total_expense
        return render_template("finance.html", entries=entries, balance=balance)

    @app.route("/financeiro/create", methods=["POST"])
    @login_required
    def create_finance():
        dt = dtparse(request.form.get("date")).date() if request.form.get("date") else date.today()
        desc = request.form.get("description")
        income = float(request.form.get("income") or 0)
        expense = float(request.form.get("expense") or 0)
        f = Finance(date=dt, description=desc, income=income, expense=expense)
        db.session.add(f)
        db.session.commit()
        flash("Lançamento financeiro registrado.", "success")
        return redirect(url_for("finance_view"))

    # ---------- EXPORTAÇÃO (Excel) ----------
    @app.route("/export/reservas.xlsx")
    @login_required
    def export_reservas_xlsx():
        qs = Reservation.query.order_by(Reservation.check_in.asc()).all()
        rows = []
        for r in qs:
            rows.append({
                "Reserva #": r.id,
                "Hóspede": r.guest.name,
                "Quarto": r.room.number,
                "Check-in": r.check_in.isoformat(),
                "Check-out": r.check_out.isoformat(),
                "Status": r.status,
                "Total": r.price_total
            })
        df = pd.DataFrame(rows)
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Reservas')
        buffer.seek(0)
        return send_file(buffer, as_attachment=True, download_name='reservas.xlsx', mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    @app.route("/export/financeiro.xlsx")
    @login_required
    def export_finance_xlsx():
        qs = Finance.query.order_by(Finance.date.desc()).all()
        rows = []
        for e in qs:
            rows.append({
                "Data": e.date.isoformat(),
                "Descrição": e.description,
                "Entrada": e.income,
                "Saída": e.expense
            })
        df = pd.DataFrame(rows)
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Financeiro')
        buffer.seek(0)
        return send_file(buffer, as_attachment=True, download_name='financeiro.xlsx', mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)
