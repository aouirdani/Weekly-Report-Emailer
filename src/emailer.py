import os, smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from jinja2 import Template

HTML_TMPL = Template("""
<!doctype html>
<html>
  <body style="font-family:system-ui, -apple-system, Segoe UI, Roboto, Arial">
    <h2>AI Jobs — Weekly Snapshot</h2>
    <p><b>Total scraped:</b> {{ stats.total_scraped }} |
       <b>Unique companies:</b> {{ stats.unique_companies }}</p>

    {% if stats.top_companies %}
    <h3>Top hiring companies</h3>
    <ul>
      {% for c, n in stats.top_companies.items() %}
        <li>{{ c }} — {{ n }}</li>
      {% endfor %}
    </ul>
    {% endif %}

    <h3>Top Engineering Roles</h3>
    <ol>
      {% for r in top.itertuples() %}
        <li><a href="{{ r.link }}">{{ r.title }}</a> — <i>{{ r.company }}</i></li>
      {% endfor %}
    </ol>

    <p style="color:#888;font-size:12px">Automated report. Data is scraped from public listings.</p>
  </body>
</html>
""".strip())

def make_message(subject: str, sender: str, recipient: str, html_body: str, text_body: str) -> MIMEMultipart:
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    return msg

def send_email(subject: str, html_body: str, text_body: str) -> None:
    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER")
    pwd  = os.getenv("SMTP_PASS")
    to   = os.getenv("EMAIL_TO")
    from_ = os.getenv("EMAIL_FROM", user)

    msg = make_message(subject, from_, to, html_body, text_body)

    with smtplib.SMTP(host, port) as server:
        server.starttls()
        server.login(user, pwd)
        server.send_message(msg)
