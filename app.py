import hmac
import os
import re
import secrets
from datetime import datetime
from functools import wraps

from flask import (
    Flask, abort, flash, g, jsonify, redirect, render_template, request,
    session, url_for,
)
import mysql.connector
from mysql.connector import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from chatbot import generate_response
from config import Config
from intent_detection import detect_intent

app = Flask(__name__)
app.config.from_object(Config)

SERIOUS_ISSUE_TERMS = re.compile(
    r"\b(unsafe|danger|emergency|fraud|scam|harassment|injured|injury|threat)\b",
    re.IGNORECASE,
)
VALID_PRIORITIES = {"Low", "Medium", "High"}
VALID_TICKET_STATUSES = {"Open", "In Progress", "Resolved"}


def get_connection():
    if "mysql_connection" not in g:
        g.mysql_connection = mysql.connector.connect(
            host=app.config["MYSQL_HOST"],
            user=app.config["MYSQL_USER"],
            password=app.config["MYSQL_PASSWORD"],
            database=app.config["MYSQL_DB"],
            charset="utf8mb4",
        )
    return g.mysql_connection


@app.teardown_appcontext
def close_connection(error=None):
    connection = g.pop("mysql_connection", None)
    if connection is not None and connection.is_connected():
        connection.close()


def fetch_one(sql, params=()):
    cursor = get_connection().cursor(dictionary=True)
    try:
        cursor.execute(sql, params)
        return cursor.fetchone()
    finally:
        cursor.close()


def fetch_all(sql, params=()):
    cursor = get_connection().cursor(dictionary=True)
    try:
        cursor.execute(sql, params)
        return cursor.fetchall()
    finally:
        cursor.close()


def execute(sql, params=()):
    connection = get_connection()
    cursor = connection.cursor()
    try:
        cursor.execute(sql, params)
        connection.commit()
        return cursor.lastrowid
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()


def require_role(role):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if session.get("role") != role:
                if role == "customer":
                    return redirect(url_for("login"))
                return redirect(url_for(f"{role}_login"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


@app.context_processor
def inject_csrf_token():
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)
    return {"csrf_token": session["_csrf_token"]}


@app.before_request
def validate_csrf_token():
    if request.method == "POST":
        expected = session.get("_csrf_token", "")
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("_csrf_token", "")
        if not expected or not hmac.compare_digest(expected, supplied):
            abort(400, description="Your form session expired. Refresh the page and try again.")


def create_ticket(conversation_id, customer_id, description, priority):
    current = fetch_one(
        """SELECT ticket_id FROM support_tickets
           WHERE conversation_id = %s AND status != 'Resolved'
           ORDER BY created_at DESC LIMIT 1""",
        (conversation_id,),
    )
    if current:
        return current["ticket_id"]

    ticket_id = f"CS-{datetime.utcnow():%Y%m%d}-{secrets.token_hex(4).upper()}"
    execute(
        """INSERT INTO support_tickets
           (ticket_id, conversation_id, customer_id, issue_description, priority, status)
           VALUES (%s, %s, %s, %s, %s, 'Open')""",
        (ticket_id, conversation_id, customer_id, description[:2000], priority),
    )
    execute(
        "UPDATE conversations SET status = 'Escalated' WHERE conversation_id = %s",
        (conversation_id,),
    )
    return ticket_id


def conversation_messages(conversation_id):
    return fetch_all(
        """SELECT message_id, sender, message_text, detected_intent, created_at
           FROM messages WHERE conversation_id = %s ORDER BY created_at, message_id""",
        (conversation_id,),
    )


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or len(name) > 120 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            flash("Enter your name and a valid email address.", "error")
        elif len(password) < 10:
            flash("Choose a password with at least 10 characters.", "error")
        elif fetch_one("SELECT customer_id FROM customers WHERE email = %s", (email,)):
            flash("An account with that email already exists. Please sign in.", "error")
        else:
            try:
                execute(
                    "INSERT INTO customers (name, email, password) VALUES (%s, %s, %s)",
                    (name, email, generate_password_hash(password)),
                )
                flash("Your account is ready. Please sign in.", "success")
                return redirect(url_for("login"))
            except IntegrityError:
                flash("An account with that email already exists. Please sign in.", "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        customer = fetch_one("SELECT * FROM customers WHERE email = %s", (email,))
        if customer and check_password_hash(customer["password"], request.form.get("password", "")):
            session.clear()
            session["role"] = "customer"
            session["customer_id"] = customer["customer_id"]
            session["name"] = customer["name"]
            flash(f"Welcome back, {customer['name']}!", "success")
            return redirect(url_for("customer_dashboard"))
        flash("Email or password was not recognized.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("index"))


@app.route("/dashboard")
@require_role("customer")
def customer_dashboard():
    customer_id = session["customer_id"]
    conversations = fetch_all(
        """SELECT c.conversation_id, c.status, c.created_at,
                  (SELECT message_text FROM messages m
                   WHERE m.conversation_id = c.conversation_id
                   ORDER BY m.message_id DESC LIMIT 1) AS last_message
           FROM conversations c WHERE c.customer_id = %s
           ORDER BY c.created_at DESC""",
        (customer_id,),
    )
    tickets = fetch_all(
        """SELECT ticket_id, conversation_id, issue_description, priority, status,
                  created_at, updated_at
           FROM support_tickets WHERE customer_id = %s ORDER BY created_at DESC""",
        (customer_id,),
    )
    return render_template("customer_dashboard.html", conversations=conversations, tickets=tickets)


@app.route("/chat")
@require_role("customer")
def new_chat():
    conversation_id = execute(
        "INSERT INTO conversations (customer_id) VALUES (%s)",
        (session["customer_id"],),
    )
    return redirect(url_for("chat", conversation_id=conversation_id))


@app.route("/chat/<int:conversation_id>")
@require_role("customer")
def chat(conversation_id):
    conversation = fetch_one(
        "SELECT * FROM conversations WHERE conversation_id = %s AND customer_id = %s",
        (conversation_id, session["customer_id"]),
    )
    if not conversation:
        abort(404)
    return render_template(
        "chat.html",
        conversation=conversation,
        messages=conversation_messages(conversation_id),
    )


@app.route("/api/chat", methods=["POST"])
@require_role("customer")
def send_chat_message():
    data = request.get_json(silent=True) or {}
    message = data.get("message", "")
    if not isinstance(message, str):
        return jsonify(error="Message must be plain text."), 400
    message = message.strip()
    try:
        conversation_id = int(data.get("conversation_id", 0))
    except (TypeError, ValueError):
        return jsonify(error="Invalid conversation."), 400
    if not message or len(message) > 2000:
        return jsonify(error="Enter a message between 1 and 2,000 characters."), 400
    conversation = fetch_one(
        """SELECT conversation_id, status FROM conversations
           WHERE conversation_id = %s AND customer_id = %s""",
        (conversation_id, session["customer_id"]),
    )
    if not conversation:
        return jsonify(error="Conversation not found."), 404

    detected = detect_intent(message)
    intent = detected["intent"]
    execute(
        """INSERT INTO messages
           (conversation_id, sender, message_text, detected_intent)
           VALUES (%s, 'customer', %s, %s)""",
        (conversation_id, message, intent),
    )

    unknown_count = 0
    if intent == "unknown_query":
        row = fetch_one(
            """SELECT COUNT(*) AS total FROM messages
               WHERE conversation_id = %s AND sender = 'customer'
               AND detected_intent = 'unknown_query'""",
            (conversation_id,),
        )
        unknown_count = row["total"]

    serious = bool(SERIOUS_ISSUE_TERMS.search(message))
    should_escalate = intent == "human_agent" or serious or unknown_count >= 3
    priority = "High" if serious else "Medium" if intent in {
        "human_agent", "payment_issues", "refund_request"
    } else "Low"

    faq = fetch_one(
        "SELECT answer FROM faq WHERE intent = %s ORDER BY faq_id LIMIT 1",
        (intent,),
    )
    response = generate_response(intent, faq["answer"] if faq else None)
    ticket_id = None
    if should_escalate:
        ticket_id = create_ticket(
            conversation_id,
            session["customer_id"],
            message,
            priority,
        )
        response = (
            f"{response} Your support ticket {ticket_id} is open. "
            "A support agent will follow up in this conversation."
        )
    elif intent == "unknown_query":
        response = f"{response} After a few attempts, I can forward this to a support agent."

    execute(
        """INSERT INTO messages
           (conversation_id, sender, message_text, detected_intent)
           VALUES (%s, 'bot', %s, %s)""",
        (conversation_id, response, intent),
    )
    return jsonify(
        conversation_id=conversation_id,
        intent=intent,
        confidence=detected["confidence"],
        response=response,
        escalated=bool(ticket_id),
        ticket_id=ticket_id,
    )


@app.route("/conversations/<int:conversation_id>")
@require_role("customer")
def customer_conversation(conversation_id):
    conversation = fetch_one(
        """SELECT * FROM conversations
           WHERE conversation_id = %s AND customer_id = %s""",
        (conversation_id, session["customer_id"]),
    )
    if not conversation:
        abort(404)
    return render_template(
        "conversation_details.html",
        conversation=conversation,
        messages=conversation_messages(conversation_id),
        admin_view=False,
    )


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        admin = fetch_one("SELECT * FROM admins WHERE username = %s", (username,))
        if admin and check_password_hash(admin["password"], request.form.get("password", "")):
            session.clear()
            session["role"] = "admin"
            session["admin_id"] = admin["admin_id"]
            session["name"] = admin["username"]
            return redirect(url_for("admin_dashboard"))
        flash("Username or password was not recognized.", "error")
    return render_template("admin_login.html", role_label="Administrator")


@app.route("/agent/login", methods=["GET", "POST"])
def agent_login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        agent = fetch_one("SELECT * FROM agents WHERE email = %s", (email,))
        if agent and check_password_hash(agent["password"], request.form.get("password", "")):
            session.clear()
            session["role"] = "agent"
            session["agent_id"] = agent["agent_id"]
            session["name"] = agent["name"]
            return redirect(url_for("agent_dashboard"))
        flash("Email or password was not recognized.", "error")
    return render_template("admin_login.html", role_label="Support agent")


@app.route("/admin")
@require_role("admin")
def admin_dashboard():
    stats = {
        "customers": fetch_one("SELECT COUNT(*) AS total FROM customers")["total"],
        "conversations": fetch_one("SELECT COUNT(*) AS total FROM conversations")["total"],
        "tickets": fetch_one("SELECT COUNT(*) AS total FROM support_tickets")["total"],
        "open": fetch_one("SELECT COUNT(*) AS total FROM support_tickets WHERE status = 'Open'")["total"],
        "escalated": fetch_one(
            "SELECT COUNT(*) AS total FROM conversations WHERE status = 'Escalated'"
        )["total"],
        "resolved": fetch_one(
            "SELECT COUNT(*) AS total FROM support_tickets WHERE status = 'Resolved'"
        )["total"],
    }
    recent_tickets = fetch_all(
        """SELECT t.ticket_id, t.issue_description, t.priority, t.status, t.created_at,
                  c.name AS customer_name, c.email AS customer_email
           FROM support_tickets t JOIN customers c ON c.customer_id = t.customer_id
           ORDER BY t.created_at DESC LIMIT 8"""
    )
    return render_template("admin_dashboard.html", stats=stats, tickets=recent_tickets)


@app.route("/admin/conversations")
@require_role("admin")
def manage_conversations():
    conversations = fetch_all(
        """SELECT v.conversation_id, v.status, v.created_at, c.name AS customer_name,
                  c.email AS customer_email,
                  (SELECT m.message_text FROM messages m
                   WHERE m.conversation_id = v.conversation_id
                   ORDER BY m.message_id DESC LIMIT 1) AS last_message
           FROM conversations v JOIN customers c ON c.customer_id = v.customer_id
           ORDER BY v.created_at DESC"""
    )
    return render_template("manage_conversations.html", conversations=conversations)


@app.route("/admin/tickets/<ticket_id>")
@require_role("admin")
def admin_ticket_detail(ticket_id):
    ticket = fetch_one(
        """SELECT t.*, c.name AS customer_name, c.email AS customer_email,
                  a.name AS agent_name
           FROM support_tickets t
           JOIN customers c ON c.customer_id = t.customer_id
           LEFT JOIN agents a ON a.agent_id = t.assigned_agent_id
           WHERE t.ticket_id = %s""",
        (ticket_id,),
    )
    if not ticket:
        abort(404)
    conversation = fetch_one(
        "SELECT conversation_id, status FROM conversations WHERE conversation_id = %s",
        (ticket["conversation_id"],),
    )
    return render_template(
        "conversation_details.html",
        conversation=conversation,
        messages=conversation_messages(ticket["conversation_id"]),
        admin_view=True,
        ticket=ticket,
    )


@app.route("/admin/customers")
@require_role("admin")
def manage_customers():
    customers = fetch_all(
        """SELECT c.customer_id, c.name, c.email, c.created_at,
                  COUNT(DISTINCT v.conversation_id) AS conversation_count,
                  COUNT(DISTINCT t.ticket_id) AS ticket_count
           FROM customers c
           LEFT JOIN conversations v ON v.customer_id = c.customer_id
           LEFT JOIN support_tickets t ON t.customer_id = c.customer_id
           GROUP BY c.customer_id ORDER BY c.created_at DESC"""
    )
    return render_template("manage_customers.html", customers=customers)


@app.route("/admin/tickets")
@require_role("admin")
def manage_tickets():
    status = request.args.get("status", "")
    priority = request.args.get("priority", "")
    conditions, params = [], []
    if status in VALID_TICKET_STATUSES:
        conditions.append("t.status = %s")
        params.append(status)
    if priority in VALID_PRIORITIES:
        conditions.append("t.priority = %s")
        params.append(priority)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    tickets = fetch_all(
        f"""SELECT t.*, c.name AS customer_name, a.name AS agent_name
            FROM support_tickets t
            JOIN customers c ON c.customer_id = t.customer_id
            LEFT JOIN agents a ON a.agent_id = t.assigned_agent_id
            {where} ORDER BY t.created_at DESC""",
        tuple(params),
    )
    agents = fetch_all("SELECT agent_id, name, email FROM agents ORDER BY name")
    return render_template(
        "manage_tickets.html",
        tickets=tickets,
        agents=agents,
        selected_status=status,
        selected_priority=priority,
    )


@app.route("/admin/tickets/<ticket_id>/update", methods=["POST"])
@require_role("admin")
def admin_update_ticket(ticket_id):
    ticket = fetch_one("SELECT * FROM support_tickets WHERE ticket_id = %s", (ticket_id,))
    if not ticket:
        abort(404)
    status = request.form.get("status", "")
    assigned = request.form.get("assigned_agent_id", "")
    if status not in VALID_TICKET_STATUSES:
        flash("Choose a valid ticket status.", "error")
        return redirect(url_for("manage_tickets"))
    agent_id = None
    if assigned:
        try:
            agent_id = int(assigned)
        except ValueError:
            flash("Choose a valid support agent.", "error")
            return redirect(url_for("manage_tickets"))
        if not fetch_one("SELECT agent_id FROM agents WHERE agent_id = %s", (agent_id,)):
            flash("That support agent was not found.", "error")
            return redirect(url_for("manage_tickets"))
    execute(
        """UPDATE support_tickets SET status = %s, assigned_agent_id = %s
           WHERE ticket_id = %s""",
        (status, agent_id, ticket_id),
    )
    if status == "Resolved":
        execute(
            """UPDATE conversations SET status = 'Resolved'
               WHERE conversation_id = %s""",
            (ticket["conversation_id"],),
        )
    elif ticket["status"] == "Resolved":
        execute(
            """UPDATE conversations SET status = 'Escalated'
               WHERE conversation_id = %s""",
            (ticket["conversation_id"],),
        )
    flash(f"Ticket {ticket_id} was updated.", "success")
    return redirect(url_for("manage_tickets"))


@app.route("/admin/conversations/<int:conversation_id>")
@require_role("admin")
def admin_conversation(conversation_id):
    conversation = fetch_one(
        """SELECT v.*, c.name AS customer_name, c.email AS customer_email
           FROM conversations v JOIN customers c ON c.customer_id = v.customer_id
           WHERE v.conversation_id = %s""",
        (conversation_id,),
    )
    if not conversation:
        abort(404)
    return render_template(
        "conversation_details.html",
        conversation=conversation,
        messages=conversation_messages(conversation_id),
        admin_view=True,
    )


@app.route("/agent")
@require_role("agent")
def agent_dashboard():
    tickets = fetch_all(
        """SELECT t.*, c.name AS customer_name, c.email AS customer_email
           FROM support_tickets t JOIN customers c ON c.customer_id = t.customer_id
           WHERE t.assigned_agent_id = %s
           ORDER BY FIELD(t.status, 'Open', 'In Progress', 'Resolved'), t.updated_at DESC""",
        (session["agent_id"],),
    )
    return render_template("agent_dashboard.html", tickets=tickets)


@app.route("/agent/tickets/<ticket_id>")
@require_role("agent")
def agent_ticket(ticket_id):
    ticket = fetch_one(
        """SELECT t.*, c.name AS customer_name, c.email AS customer_email
           FROM support_tickets t JOIN customers c ON c.customer_id = t.customer_id
           WHERE t.ticket_id = %s AND t.assigned_agent_id = %s""",
        (ticket_id, session["agent_id"]),
    )
    if not ticket:
        abort(404)
    return render_template(
        "conversation_details.html",
        conversation={"conversation_id": ticket["conversation_id"], "status": ticket["status"]},
        messages=conversation_messages(ticket["conversation_id"]),
        admin_view=False,
        agent_view=True,
        ticket=ticket,
    )


@app.route("/agent/tickets/<ticket_id>/reply", methods=["POST"])
@require_role("agent")
def agent_reply(ticket_id):
    ticket = fetch_one(
        """SELECT * FROM support_tickets
           WHERE ticket_id = %s AND assigned_agent_id = %s""",
        (ticket_id, session["agent_id"]),
    )
    if not ticket:
        abort(404)
    message = request.form.get("message", "").strip()
    status = request.form.get("status", ticket["status"])
    if not message or len(message) > 2000:
        flash("Enter a reply between 1 and 2,000 characters.", "error")
    elif status not in VALID_TICKET_STATUSES:
        flash("Choose a valid ticket status.", "error")
    else:
        execute(
            """INSERT INTO messages (conversation_id, sender, message_text)
               VALUES (%s, 'agent', %s)""",
            (ticket["conversation_id"], message),
        )
        execute(
            "UPDATE support_tickets SET status = %s WHERE ticket_id = %s",
            (status, ticket_id),
        )
        conversation_status = "Resolved" if status == "Resolved" else "Escalated"
        execute(
            "UPDATE conversations SET status = %s WHERE conversation_id = %s",
            (conversation_status, ticket["conversation_id"]),
        )
        flash("Your reply was sent to the customer.", "success")
    return redirect(url_for("agent_ticket", ticket_id=ticket_id))


@app.cli.command("seed-users")
def seed_users():
    """Create or update the initial admin and agent from environment variables."""
    admin_name = os.getenv("ADMIN_USERNAME", "").strip()
    admin_password = os.getenv("ADMIN_PASSWORD", "")
    agent_name = os.getenv("AGENT_NAME", "").strip()
    agent_email = os.getenv("AGENT_EMAIL", "").strip().lower()
    agent_password = os.getenv("AGENT_PASSWORD", "")
    if not all((admin_name, agent_name, agent_email, admin_password, agent_password)):
        raise SystemExit("Set ADMIN_USERNAME, ADMIN_PASSWORD, AGENT_NAME, AGENT_EMAIL and AGENT_PASSWORD in .env.")
    if len(admin_password) < 10 or len(agent_password) < 10:
        raise SystemExit("Admin and agent passwords must each be at least 10 characters.")
    execute(
        """INSERT INTO admins (username, password) VALUES (%s, %s)
           ON DUPLICATE KEY UPDATE password = VALUES(password)""",
        (admin_name, generate_password_hash(admin_password)),
    )
    execute(
        """INSERT INTO agents (name, email, password) VALUES (%s, %s, %s)
           ON DUPLICATE KEY UPDATE name = VALUES(name), password = VALUES(password)""",
        (agent_name, agent_email, generate_password_hash(agent_password)),
    )
    print("Admin and support agent accounts are ready.")


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "0") == "1")
