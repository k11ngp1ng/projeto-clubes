import hmac
import json
import os
import re
import secrets
import sqlite3
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from flask import Blueprint
from werkzeug.exceptions import HTTPException

from database import close_db, db, init
from features import (install, ensure_defaults, space_for, check_schedule, check_debt,
                      booking_charge, cancel_booking_charge, audit, notify, Invalid)

CATEGORIES = ("Associado", "Fundador", "Convidado", "Simpatizante")
STATES = [
    "AC",
    "AL",
    "AP",
    "AM",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MT",
    "MS",
    "MG",
    "PA",
    "PB",
    "PR",
    "PE",
    "PI",
    "RJ",
    "RN",
    "RS",
    "RO",
    "RR",
    "SC",
    "SP",
    "SE",
    "TO",
]
CLUB_FIELDS = [
    ("name", "Nome do clube"),
    ("initials", "Sigla"),
    ("address", "Endereço"),
    ("district", "Bairro"),
    ("city", "Cidade"),
    ("uf", "UF"),
    ("phone", "Telefone"),
    ("email", "E-mail"),
    ("fee", "Mensalidade (R$)"),
]


class FormError(ValueError):
    pass


def input_data():
    if request.blueprint == "mobile":
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or any(not isinstance(v, str) for v in data.values()):
            raise FormError("Envie os campos em um objeto JSON com valores de texto.")
        return data
    return request.form


def field(name, limit=200):
    value = input_data().get(name, "").strip()
    if not value or len(value) > limit:
        raise FormError("Confira os campos obrigatórios e o tamanho do texto.")
    return value


def choice(name, options):
    value = field(name)
    if value not in options:
        raise FormError("Selecione uma opção válida.")
    return value


def email():
    value = field("email").lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise FormError("Informe um e-mail válido.")
    return value


def birth():
    value = field("birth")
    try:
        birthday = date.fromisoformat(value)
    except ValueError:
        raise FormError("Informe uma data de nascimento válida.")
    if birthday > date.today():
        raise FormError("O nascimento deve ser hoje ou em uma data anterior.")
    return birthday.isoformat()


def instant(key):
    try:
        return datetime.strptime(field(key), "%Y-%m-%dT%H:%M").isoformat(
            timespec="minutes"
        )
    except ValueError:
        raise FormError("Confira a data e o horário.")


def new_password():
    value = input_data().get("password", "")
    if not 8 <= len(value) <= 128:
        raise FormError("Use uma senha de 8 a 128 caracteres.")
    return generate_password_hash(value)


def require(*roles):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user:
                return redirect(url_for("login"))
            if g.user["role"] not in roles or g.user["status"] != "ativo":
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorate


def one(sql, args=()):
    row = db().execute(sql, args).fetchone()
    if row is None:
        abort(404)
    return row


def rows(sql, args=()):
    return db().execute(sql, args).fetchall()


def register_member():
    cid = field("club")
    one("SELECT id FROM clubs WHERE id=?", (cid,))
    cpf = re.sub(r"[.\s-]", "", field("cpf"))
    if not re.fullmatch(r"[0-9]{11}", cpf):
        raise FormError("Informe os 11 dígitos do CPF.")
    data = (
        cid,
        field("name"),
        email(),
        new_password(),
        choice("category", CATEGORIES[2:]),
        cpf,
        field("address"),
        field("district"),
        field("city"),
        choice("uf", STATES),
        field("phone"),
        field("sex"),
        field("civil"),
        birth(),
        input_data().get("interests", "")[:300],
    )
    with db():
        db().execute(
            """INSERT INTO users(club,name,email,password,role,status,category,cpf,address,
            district,city,uf,phone,sex,civil,birth,interests) VALUES(?,?,?,?,'associado','pendente',
            ?,?,?,?,?,?,?,?,?,?,?)""",
            data,
        )


def authenticate():
    data = input_data()
    user = db().execute(
        "SELECT * FROM users WHERE email=?", (data.get("email", "").strip(),)
    ).fetchone()
    if user and check_password_hash(user["password"], data.get("password", "")):
        return user
    return None


def create_app(instance_path=None):
    app = Flask(__name__, instance_path=instance_path)
    folder = Path(app.instance_path)
    folder.mkdir(parents=True, exist_ok=True)
    key = folder / "session.key"
    if not key.exists():
        key.write_bytes(secrets.token_bytes(32))
    app.config.update(
        SECRET_KEY=key.read_bytes(),
        DATABASE=folder / "clubes.sqlite",
        MAX_CONTENT_LENGTH=65536,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_HTTPONLY=True,
    )
    app.teardown_appcontext(close_db)
    init(app)
    app.jinja_env.filters["when"] = lambda s: datetime.fromisoformat(s).strftime(
        "%d/%m/%Y · %H:%M"
    )
    app.jinja_env.filters["money"] = lambda v: f"R$ {v // 100},{v % 100:02d}"
    app.jinja_env.filters["period"] = lambda v: f"{v[5:7]}/{v[:4]}"
    app.jinja_env.globals.update(
        categories=CATEGORIES, states=STATES, club_fields=CLUB_FIELDS
    )

    app.register_blueprint(mobile)
    install(app)

    @app.before_request
    def identify():
        g.user = (
            db()
            .execute("SELECT * FROM users WHERE id=?", (session.get("uid"),))
            .fetchone()
        )
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(24)
        if request.method == "POST" and request.endpoint != 'payments.webhook':
            token = (
                request.headers.get("X-CSRF-Token", "")
                if request.path.startswith('/api/')
                else request.form.get("csrf", "")
            )
            if not hmac.compare_digest(token.encode(), session["csrf"].encode()):
                abort(400, "Sessão inválida. Entre novamente.")

    @app.route("/")
    def home():
        city = request.args.get("cidade", "")
        clubs = rows(
            "SELECT * FROM clubs WHERE ?='' OR city=? ORDER BY city,name", (city, city)
        )
        return render_template(
            "home.html",
            clubs=clubs,
            city=city,
            cities=rows("SELECT DISTINCT city FROM clubs ORDER BY city"),
        )

    @app.route("/clubes/<int:cid>")
    def club(cid):
        item = one("SELECT * FROM clubs WHERE id=?", (cid,))
        internal = (
            g.user
            and g.user["status"] == "ativo"
            and (g.user["role"] == "super" or g.user["club"] == cid)
        )
        events = rows(
            """SELECT * FROM events WHERE club=? AND cancelled=0 AND (audience='Público' OR ?)
                         AND starts>=? ORDER BY starts""",
            (cid, bool(internal), date.today().isoformat()),
        )
        bookings = rows(
            """SELECT b.starts,b.ends,s.name AS space_name FROM bookings b LEFT JOIN spaces s ON s.id=b.space WHERE b.club=? AND b.status='Aprovada'
                           AND ends>=? ORDER BY starts""",
            (cid, datetime.now().isoformat(timespec="minutes")),
        )
        return render_template("club.html", club=item, events=events, bookings=bookings)

    @app.route("/entrar", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = authenticate()
            if user:
                session.clear()
                session["uid"] = user["id"]
                return redirect(url_for("panel"))
            flash("E-mail ou senha incorretos.", "erro")
        return render_template("login.html")

    @app.post("/sair")
    def logout():
        session.clear()
        return redirect(url_for("home"))

    @app.route("/cadastro", methods=["GET", "POST"])
    def signup():
        if request.method == "POST":
            try:
                register_member()
                flash("Cadastro enviado. Entre para acompanhar a aprovação.")
                return redirect(url_for("login"))
            except FormError as e:
                flash(str(e), "erro")
            except sqlite3.IntegrityError:
                flash("Já existe cadastro com esse e-mail ou CPF no clube.", "erro")
        return render_template(
            "signup.html", clubs=rows("SELECT * FROM clubs ORDER BY name")
        )

    @app.get("/painel")
    def panel():
        if not g.user:
            return redirect(url_for("login"))
        if g.user["status"] != "ativo":
            return render_template("pending.html")
        if g.user['role']=='portaria':
            return redirect(url_for('features.hub',modulo='portaria'))
        role, cid, uid = (g.user[k] for k in ("role", "club", "id"))
        if role == "super":
            cid = (
                request.args.get("clube", type=int)
                or one("SELECT min(id) AS id FROM clubs")["id"]
            )
        item = one("SELECT * FROM clubs WHERE id=?", (cid,))
        manager = role in ("super", "presidente")
        member = role == "associado"
        ctx = {
            "club": item,
            "manager": manager,
            "member": member,
            "finance": role in ("super", "tesoureiro"),
            "clubs": rows("SELECT * FROM clubs ORDER BY name")
            if role == "super"
            else [],
            "month": date.today().strftime("%Y-%m"),
            "today": datetime.now().isoformat(timespec="minutes"),
            "search": request.args.get("busca", "").strip()[:200],
            "member_status": request.args.get("situacao", ""),
            "spaces": rows('SELECT * FROM spaces WHERE club=? AND active=1 ORDER BY id', (cid,)),
        }
        if manager:
            ctx["members"] = rows(
                """SELECT * FROM users WHERE club=? AND role='associado'
                                     ORDER BY status='pendente' DESC,name""",
                (cid,),
            )
        if manager or member:
            ctx["tickets"] = rows(
                """SELECT t.*,u.name FROM tickets t JOIN users u ON u.id=t.member
                                     WHERE u.club=? AND (? OR u.id=?) ORDER BY t.id DESC""",
                (cid, manager, uid),
            )
            ctx["bookings"] = rows(
                """SELECT b.*,u.name FROM bookings b JOIN users u ON u.id=b.member
                                      WHERE b.club=? AND (? OR u.id=?) ORDER BY starts DESC""",
                (cid, manager, uid),
            )
        if member:
            ctx["deps"] = rows(
                "SELECT * FROM dependents WHERE member=? AND active=1 ORDER BY name", (uid,)
            )
        if ctx["finance"] or member:
            ctx["dues"] = rows(
                """SELECT d.*,u.name FROM dues d JOIN users u ON u.id=d.member
                                  WHERE u.club=? AND (? OR u.id=?) ORDER BY period DESC,u.name""",
                (cid, ctx["finance"], uid),
            )
        ctx["events"] = rows(
            "SELECT * FROM events WHERE club=? AND cancelled=0 AND starts>=? ORDER BY starts",
            (cid, ctx["today"]),
        ) if manager or member else []
        ctx["stats"] = {
            "active": sum(m["status"] == "ativo" for m in ctx.get("members", [])),
            "pending": sum(m["status"] == "pendente" for m in ctx.get("members", [])),
            "bookings": sum(b["status"] == "Pendente" for b in ctx.get("bookings", [])),
            "tickets": sum(not t["reply"] for t in ctx.get("tickets", [])),
            "open": sum(d["amount"] for d in ctx.get("dues", []) if not d["paid"]),
            "paid": sum(d["amount"] for d in ctx.get("dues", []) if d["paid"]),
        }
        if ctx['finance'] or member:
            totals=one("SELECT COALESCE(sum(CASE WHEN status='Aberta' THEN amount ELSE 0 END),0) AS open,COALESCE(sum(CASE WHEN status='Paga' THEN amount ELSE 0 END),0) AS paid FROM charges WHERE club=? AND (? OR member=?)",(cid,ctx['finance'],uid))
            ctx['stats']['open']+=totals['open']
            ctx['stats']['paid']+=totals['paid']
        if manager:
            term = ctx["search"].casefold()
            ctx["members"] = [m for m in ctx["members"]
                if (not term or term in f"{m['name']} {m['email']} {m['cpf'] or ''}".casefold())
                and (not ctx["member_status"] or m["status"] == ctx["member_status"])]
        return render_template("panel.html", **ctx)

    @app.post("/painel/<int:cid>/<action>")
    @require("super", "presidente", "tesoureiro", "associado", "portaria")
    def change(cid, action):
        role, uid = g.user["role"], g.user["id"]
        if role != "super" and g.user["club"] != cid:
            abort(403)
        item = one("SELECT * FROM clubs WHERE id=?", (cid,))
        access = {
            "super": {
                "novo-clube",
                "clube",
                "equipe",
                "socio",
                "evento",
                "decidir",
                "responder",
                "gerar",
                "pagar",
            },
            "presidente": {"clube", "socio", "evento", "decidir", "responder"},
            "tesoureiro": {"gerar", "pagar"},
            "associado": {"dependente", "reserva", "mensagem", "cancelar"},
            "portaria": set(),
        }
        if action != "senha" and action not in access[role]:
            abort(403)
        try:
            with db():
                db().execute("BEGIN IMMEDIATE")
                before = None
                if action=='socio':
                    before = dict(one("SELECT status,category FROM users WHERE id=? AND club=? AND role='associado'", (field('id'),cid)))
                elif action=='clube':
                    before = dict(item)
                message = apply_change(action, item, uid)
                details = ''
                if before is not None:
                    after=dict(one('SELECT status,category FROM users WHERE id=?',(field('id'),))) if action=='socio' else dict(one('SELECT * FROM clubs WHERE id=?',(cid,)))
                    details=json.dumps({key:{'antes':value,'depois':after[key]} for key,value in before.items() if after[key]!=value},ensure_ascii=False)
                audit(cid, action, input_data().get('id',''),details)
                if action=='cancelar':
                    from payments import flush_cancellations
                    if flush_cancellations(cid):
                        message+=' Há cancelamento pendente de confirmação pelo provedor; procure a tesouraria.'
            flash(message)
        except (FormError, Invalid) as e:
            flash(str(e), "erro")
        except sqlite3.IntegrityError:
            flash("Registro duplicado. Confira a sigla ou o e-mail informado.", "erro")
        section = {
            "socio": "socios",
            "evento": "eventos",
            "reserva": "salao",
            "decidir": "salao",
            "mensagem": "mensagens",
            "responder": "mensagens",
            "gerar": "mensalidades",
            "pagar": "mensalidades",
            "dependente": "dependentes",
            "cancelar": "salao",
            "senha": "conta",
        }.get(action, "gestao")
        return redirect(url_for("panel", clube=cid, aba=section))

    return app


def apply_change(action, club, uid):
    con, cid = db(), club["id"]
    if action == "senha":
        account = one("SELECT password FROM users WHERE id=?", (uid,))
        if not check_password_hash(account["password"], input_data().get("current_password", "")):
            raise FormError("A senha atual está incorreta.")
        hashed = new_password()
        if input_data().get("password") != input_data().get("confirm_password"):
            raise FormError("A confirmação da nova senha não confere.")
        con.execute("UPDATE users SET password=? WHERE id=?", (hashed, uid))
        return "Senha alterada. Use a nova senha no próximo acesso."
    if action == "cancelar":
        booking = one("SELECT * FROM bookings WHERE id=? AND club=? AND member=?",
                      (field("id"), cid, uid))
        if booking["status"] not in ("Pendente", "Aprovada"):
            raise FormError("Esta reserva já foi encerrada.")
        if booking["starts"] <= datetime.now().isoformat(timespec="minutes"):
            raise FormError("Só é possível cancelar uma reserva antes do início.")
        space = space_for(cid, booking['space'])
        from datetime import timedelta
        if datetime.fromisoformat(booking['starts'])-datetime.now()<timedelta(hours=space['cancel_hours']):
            raise FormError('O prazo de cancelamento deste espaço terminou.')
        con.execute("UPDATE bookings SET status='Cancelada' WHERE id=?", (booking["id"],))
        cancel_booking_charge(booking['id'])
        return "Reserva cancelada. O horário foi liberado na agenda."
    if action in ("clube", "novo-clube"):
        try:
            fee = Decimal(field("fee").replace(",", "."))
            if (
                not fee.is_finite()
                or not 0 <= fee <= 999999
                or fee * 100 != int(fee * 100)
            ):
                raise InvalidOperation
        except InvalidOperation:
            raise FormError("Informe um valor válido, com até duas casas decimais.")
        data = (
            field("name"),
            field("initials", 12).upper(),
            field("address"),
            field("district"),
            field("city"),
            choice("uf", STATES),
            field("phone"),
            email(),
            int(fee * 100),
        )
        if action == "clube":
            con.execute(
                "UPDATE clubs SET name=?,initials=?,address=?,district=?,city=?,uf=?,phone=?,email=?,fee=? WHERE id=?",
                (*data, cid),
            )
        else:
            created = con.execute(
                "INSERT INTO clubs(name,initials,address,district,city,uf,phone,email,fee) VALUES(?,?,?,?,?,?,?,?,?)",
                data,
            ).lastrowid
            ensure_defaults(created)
        return "Clube salvo."
    if action == "equipe":
        con.execute(
            "INSERT INTO users(club,name,email,password,role) VALUES(?,?,?,?,?)",
            (
                cid,
                field("name"),
                email(),
                new_password(),
                choice("role", ("presidente", "tesoureiro", "portaria")),
            ),
        )
        return "Acesso da equipe criado."
    if action == "socio":
        mid = field("id")
        one(
            "SELECT id FROM users WHERE id=? AND club=? AND role='associado'",
            (mid, cid),
        )
        con.execute(
            "UPDATE users SET status=?,category=? WHERE id=?",
            (
                choice("status", ("ativo", "recusado", "suspenso")),
                choice("category", CATEGORIES),
                mid,
            ),
        )
        notify(cid,mid,'Cadastro atualizado','Sua situação no clube foi atualizada. Consulte sua área de associado.')
        return "Situação do sócio atualizada."
    if action == "evento":
        starts = instant("starts")
        if starts <= datetime.now().isoformat(timespec="minutes"):
            raise FormError("Escolha uma data futura para publicar o evento.")
        from datetime import timedelta
        ends = instant('ends') if input_data().get('ends') else (datetime.fromisoformat(starts)+timedelta(hours=3)).isoformat(timespec='minutes')
        if ends<=starts:
            raise FormError('O término do evento deve ser posterior ao início.')
        space = space_for(cid,input_data().get('space')) if input_data().get('space') else None
        if space:
            check_schedule(cid,space['id'],starts,ends)
        from features import integer, money
        capacity = integer('capacity',1,space['capacity'] if space else 100000, str(space['capacity'] if space else 100))
        con.execute(
            "INSERT INTO events(club,name,starts,audience,target,ends,space,capacity,fee,cancel_hours,description) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                cid,
                field("name"),
                starts,
                choice("audience", ("Público", "Associados")),
                field("target"),
                ends, space['id'] if space else None, capacity, money('fee','0'),
                integer('cancel_hours',0,720,'24'),input_data().get('description','')[:4000],
            ),
        )
        return "Evento publicado na página do clube."
    if action == "dependente":
        con.execute(
            "INSERT INTO dependents(member,name,birth,relation) VALUES(?,?,?,?)",
            (uid, field("name"), birth(), field("relation")),
        )
        return "Dependente cadastrado."
    if action == "mensagem":
        con.execute(
            "INSERT INTO tickets(member,kind,body,created) VALUES(?,?,?,?)",
            (
                uid,
                choice("kind", ("Solicitação", "Reclamação")),
                field("body", 2000),
                date.today().isoformat(),
            ),
        )
        return "Mensagem enviada à presidência."
    if action == "responder":
        tid = field("id")
        one(
            "SELECT t.id FROM tickets t JOIN users u ON u.id=t.member WHERE t.id=? AND u.club=?",
            (tid, cid),
        )
        con.execute(
            "UPDATE tickets SET reply=? WHERE id=?", (field("reply", 2000), tid)
        )
        ticket = one('SELECT member FROM tickets WHERE id=?',(tid,))
        notify(cid,ticket['member'],'Resposta da presidência','Sua solicitação recebeu uma resposta. Consulte Mensagens.')
        return "Resposta disponível para o sócio."
    if action in ("reserva", "decidir"):
        if action == "reserva":
            check_debt(cid,uid)
            space = space_for(cid,input_data().get('space'))
            start, end = instant("starts"), instant("ends")
            if start < datetime.now().isoformat(timespec="minutes") or end <= start:
                raise FormError(
                    "Escolha um início futuro e um término posterior ao início."
                )
            from datetime import timedelta
            ahead = datetime.fromisoformat(start)-datetime.now()
            if ahead < timedelta(hours=space['min_hours']) or ahead>timedelta(days=space['max_days']):
                raise FormError('Confira a antecedência mínima e máxima deste espaço.')
        else:
            bid = field("id")
            booking = one("SELECT * FROM bookings WHERE id=? AND club=?", (bid, cid))
            if booking["status"] != "Pendente":
                raise FormError("Esta reserva já foi analisada.")
            status = choice("status", ("Aprovada", "Recusada"))
            if status == "Recusada":
                con.execute("UPDATE bookings SET status=? WHERE id=?", (status, bid))
                return "Reserva recusada."
            start, end = booking["starts"], booking["ends"]
            space = space_for(cid,booking['space'])
            check_debt(cid,booking['member'])
            if start <= datetime.now().isoformat(timespec="minutes"):
                raise FormError("Não é possível aprovar uma reserva que já começou.")
        try:
            check_schedule(cid,space['id'],start,end)
        except Invalid as error:
            raise FormError(str(error))
        if action == "reserva":
            con.execute(
                """INSERT INTO bookings(club,member,purpose,starts,ends,status,space)
                           VALUES(?,?,?,?,?,'Pendente',?)""",
                (cid, uid, field("purpose"), start, end,space['id']),
            )
            return "Pedido de reserva enviado à presidência."
        con.execute("UPDATE bookings SET status=? WHERE id=?", (status, bid))
        booking_charge(booking)
        notify(cid,booking['member'],'Reserva aprovada',space['name']+' · '+start)
        return "Reserva aprovada e incluída na agenda."
    if action == "gerar":
        period = field("period")
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", period):
            raise FormError("Informe o mês de referência.")
        count = con.execute(
            """INSERT INTO dues(member,period,amount)
                               SELECT id,?,? FROM users WHERE club=? AND role='associado' AND status='ativo'
                               AND NOT EXISTS(SELECT 1 FROM charges c WHERE c.member=users.id AND c.contract IS NOT NULL AND substr(c.due,1,7)=? AND c.status!='Cancelada')
                               ON CONFLICT(member,period) DO NOTHING""",
            (period, club["fee"], cid,period),
        ).rowcount
        return f"Mensalidades geradas: {count}."
    if action == "pagar":
        did = field("id")
        one(
            "SELECT d.id FROM dues d JOIN users u ON u.id=d.member WHERE d.id=? AND u.club=?",
            (did, cid),
        )
        con.execute(
            "UPDATE dues SET paid=? WHERE id=? AND paid IS NULL",
            (date.today().isoformat(), did),
        )
        return "Pagamento registrado."


mobile = Blueprint("mobile", __name__, url_prefix="/api")


@mobile.errorhandler(FormError)
@mobile.errorhandler(Invalid)
def invalid_field(error):
    return {"message": str(error)}, 400


@mobile.errorhandler(HTTPException)
def api_error(error):
    return {"message": error.description}, error.code


@mobile.get("/inicio")
def mobile_start():
    clubs = rows("SELECT id,name,city FROM clubs ORDER BY city,name")
    return {"csrf": session["csrf"], "clubs": [dict(c) for c in clubs], "states": STATES}


@mobile.post("/cadastro")
def mobile_signup():
    try:
        register_member()
    except sqlite3.IntegrityError:
        return {"message": "Já existe cadastro com esse e-mail ou CPF no clube."}, 409
    return {"message": "Cadastro enviado. Entre para acompanhar a aprovação."}, 201


@mobile.post("/entrar")
def mobile_login():
    user = authenticate()
    if not user:
        abort(401, "E-mail ou senha incorretos.")
    if user["role"] != "associado":
        abort(403, "Use a aplicação web para acessar o painel da equipe.")
    session.clear()
    session.update(uid=user["id"], csrf=secrets.token_hex(24))
    return {"csrf": session["csrf"]}


def current_member():
    if not g.user:
        abort(401, "Entre novamente para continuar.")
    if g.user["role"] != "associado":
        abort(403, "Acesso exclusivo de sócios.")
    return g.user


@mobile.get("/painel")
def mobile_panel():
    member = current_member()
    uid, cid = member["id"], member["club"]
    club = one("SELECT name FROM clubs WHERE id=?", (cid,))
    data = {
        "name": member["name"], "status": member["status"], "club": club["name"],
        "category": member["category"],
        "vote": member["status"] == "ativo" and member["category"] in CATEGORIES[:2],
        "dues": [], "bookings": [], "tickets": [], "dependents": [], "events": [],
    }
    if member["status"] == "ativo":
        queries = {
            "dues": "SELECT period,amount,paid FROM dues WHERE member=? ORDER BY period DESC",
            "bookings": "SELECT b.id,b.purpose,b.starts,b.ends,b.status,b.space AS spaceId,s.name AS spaceName FROM bookings b LEFT JOIN spaces s ON s.id=b.space WHERE b.member=? ORDER BY b.starts DESC",
            "tickets": "SELECT kind,body,reply,created FROM tickets WHERE member=? ORDER BY id DESC",
            "dependents": "SELECT id,name,birth,relation FROM dependents WHERE member=? AND active=1 ORDER BY name",
        }
        for key, query in queries.items():
            data[key] = [dict(r) for r in rows(query, (uid,))]
        data["events"] = [dict(r) for r in rows(
            "SELECT name,starts,audience,target FROM events WHERE club=? AND cancelled=0 AND starts>=? ORDER BY starts",
            (cid, datetime.now().isoformat(timespec="minutes")))]
    return data


@mobile.post("/reservas", defaults={"action": "reserva"})
@mobile.post("/mensagens", defaults={"action": "mensagem"})
@mobile.post("/reservas/cancelar", defaults={"action": "cancelar"})
@mobile.post("/dependentes", defaults={"action": "dependente"})
@mobile.post("/senha", defaults={"action": "senha"})
def mobile_request(action):
    with db():
        db().execute("BEGIN IMMEDIATE")
        member = current_member()
        active = one("SELECT * FROM users WHERE id=?", (member["id"],))
        if active["status"] != "ativo" or active["role"] != "associado":
            abort(403, "Seu cadastro precisa estar aprovado.")
        club = one("SELECT * FROM clubs WHERE id=?", (active["club"],))
        message = apply_change(action, club, active["id"])
        audit(club['id'],action,input_data().get('id',''))
        if action=='cancelar':
            from payments import flush_cancellations
            if flush_cancellations(club['id']):
                message+=' Há cancelamento pendente no provedor; procure a tesouraria.'
    return {"message": message}, 201


if __name__ == "__main__":
    from waitress import serve

    app = create_app()
    port = int(os.environ.get("PORT", "8000"))
    print(f"Clubes: http://127.0.0.1:{port}", flush=True)
    demo_access = Path(app.instance_path) / 'acesso-demo.txt'
    if demo_access.exists():
        print(demo_access.read_text(encoding='utf-8'), flush=True)
    serve(app, host=os.environ.get("CLUBES_HOST", "127.0.0.1"), port=port)
