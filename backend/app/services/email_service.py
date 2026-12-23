"""Outgoing email (SMTP). Falls back to console output when SMTP is not configured."""

import smtplib
import ssl
from email.message import EmailMessage

from app.config.settings import settings
from app.utils.logger import logger


def smtp_configured() -> bool:
    return bool(settings.SMTP_HOST and settings.SMTP_FROM_EMAIL)


def send_email(to_email: str, subject: str, text_body: str, html_body: str | None = None,
               attachments: list[tuple[str, bytes]] | None = None) -> bool:
    """Send an email. Returns True when sent via SMTP, False when only logged to the console."""
    if not smtp_configured():
        print(
            "\n" + "=" * 60
            + f"\n[DEV EMAIL - SMTP not configured]\nTo: {to_email}\nSubject: {subject}\n\n{text_body}\n"
            + "=" * 60 + "\n",
            flush=True,
        )
        return False

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
    msg["To"] = to_email
    msg.set_content(text_body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    for filename, content in attachments or []:
        msg.add_attachment(content, maintype="application", subtype="octet-stream", filename=filename)

    context = ssl.create_default_context()
    if settings.SMTP_PORT == 465:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, context=context, timeout=20) as server:
            if settings.SMTP_USERNAME:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)
    else:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as server:
            if settings.SMTP_USE_TLS:
                server.starttls(context=context)
            if settings.SMTP_USERNAME:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            server.send_message(msg)

    logger.info(f"Email sent to {to_email}: {subject}")
    return True


def send_otp_email(to_email: str, name: str, otp: str) -> bool:
    minutes = settings.OTP_EXPIRY_MINUTES
    subject = f"{otp} is your SEO Pilot verification code"
    text = (
        f"Hi {name or 'there'},\n\n"
        f"Your SEO Pilot verification code is: {otp}\n\n"
        f"It expires in {minutes} minutes. If you did not create an account, ignore this email."
    )
    html = f"""
    <div style="font-family:Arial,sans-serif;max-width:480px;margin:auto">
      <h2 style="color:#4f46e5">SEO Pilot</h2>
      <p>Hi {name or 'there'},</p>
      <p>Your verification code is:</p>
      <p style="font-size:32px;font-weight:bold;letter-spacing:8px">{otp}</p>
      <p style="color:#666">It expires in {minutes} minutes. If you did not create an account, ignore this email.</p>
    </div>
    """
    return send_email(to_email, subject, text, html)


def send_password_reset_email(to_email: str, name: str, otp: str) -> bool:
    minutes = settings.OTP_EXPIRY_MINUTES
    subject = f"{otp} is your SEO Pilot password reset code"
    text = (
        f"Hi {name or 'there'},\n\n"
        f"Someone asked to reset the password for {to_email}.\n"
        f"Your reset code is: {otp}\n\n"
        f"It expires in {minutes} minutes. If this wasn't you, ignore this email: your password stays the same."
    )
    html = f"""
    <div style="font-family:Arial,sans-serif;max-width:480px;margin:auto">
      <h2 style="color:#4f46e5">SEO Pilot</h2>
      <p>Hi {name or 'there'},</p>
      <p>Someone asked to reset the password for <strong>{to_email}</strong>. Your reset code is:</p>
      <p style="font-size:32px;font-weight:bold;letter-spacing:8px">{otp}</p>
      <p style="color:#666">It expires in {minutes} minutes. If this wasn't you, ignore this email: your password stays the same.</p>
    </div>
    """
    return send_email(to_email, subject, text, html)


def send_email_change_code(to_email: str, name: str, otp: str) -> bool:
    """Code for a new login email. The name is left out: this address may not be the customer's."""
    minutes = settings.OTP_EXPIRY_MINUTES
    subject = f"{otp} is your SEO Pilot code to confirm this email"
    text = (
        f"Someone asked to use {to_email} to sign in to their SEO Pilot account.\n"
        f"The code to confirm is: {otp}\n\n"
        f"It expires in {minutes} minutes. If this wasn't you, ignore this email: nothing will change."
    )
    return send_email(to_email, subject, text)


def send_account_change_email(to_email: str, name: str, what: str) -> bool:
    """Security notice after an admin changed someone's login details."""
    subject = "Your SEO Pilot login details were changed"
    text = (
        f"Hi {name or 'there'},\n\n"
        f"An administrator changed your SEO Pilot {what}.\n"
        "If you didn't expect this, contact support."
    )
    return send_email(to_email, subject, text)
