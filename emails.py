"""
ClearGive — emails.py (Enhanced)
Uses smtplib directly with proper Gmail configuration

Setup in .env:
  MAIL_USERNAME=yourgmail@gmail.com
  MAIL_PASSWORD=abcdabcdabcdabcd   (Gmail App Password)

Get Gmail App Password:
  1. Go to myaccount.google.com
  2. Click "Security" in left sidebar
  3. Enable "2-Step Verification" if not already done
  4. Go back to Security, scroll down to "App passwords"
  5. Select "Mail" and "Windows Computer" (or your device)
  6. Copy the generated 16-character password
  7. Paste it as MAIL_PASSWORD in .env
"""

import smtplib
import ssl
import os
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr

logger = logging.getLogger(__name__)

# Configuration
MAIL_USER = os.getenv('MAIL_USERNAME', '').strip()
MAIL_PASS = os.getenv('MAIL_PASSWORD', '').strip()
BASE_URL = 'http://localhost:5000'

# Gmail SMTP settings
SMTP_SERVER = 'smtp.gmail.com'
SMTP_PORT = 587


def _ensure_configured():
    """Check if email is configured"""
    if not MAIL_USER or not MAIL_PASS:
        return False
    return True


def _send(to_email, subject, body, is_html=False):
    """Send email using SMTP - returns (success, message)"""
    
    if not isinstance(to_email, str) or '@' not in to_email:
        return False, "Invalid recipient email"
    
    if not _ensure_configured():
        return False, "Email not configured - set MAIL_USERNAME and MAIL_PASSWORD in .env"
    
    try:
        # Create message
        msg = MIMEMultipart('alternative')
        msg['Subject'] = subject
        msg['From'] = formataddr(('ClearGive', MAIL_USER))
        msg['To'] = to_email
        
        # Add body
        content_type = 'html' if is_html else 'plain'
        msg.attach(MIMEText(body, content_type, 'utf-8'))
        
        # Send via Gmail SMTP
        context = ssl.create_default_context()
        
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=10) as server:
            server.starttls(context=context)
            server.login(MAIL_USER, MAIL_PASS)
            server.send_message(msg)
        
        logger.info(f'Email sent: "{subject}" → {to_email}')
        return True, "Email sent successfully"
        
    except smtplib.SMTPAuthenticationError as e:
        error_msg = (
            'Gmail authentication failed. This usually means:\n'
            '1. MAIL_PASSWORD is incorrect (use App Password, not main password)\n'
            '2. 2-Step Verification not enabled on Gmail account\n'
            '3. App Password not generated from Security settings\n\n'
            'Fix: Get your 16-char App Password from myaccount.google.com → Security → App Passwords'
        )
        logger.error(f'Email auth error: {error_msg}')
        return False, error_msg
        
    except smtplib.SMTPException as e:
        error_msg = f'SMTP error: {str(e)}'
        logger.error(f'Email SMTP error: {error_msg}')
        return False, error_msg
        
    except Exception as e:
        error_msg = f'{type(e).__name__}: {str(e)}'
        logger.error(f'Email send error: {error_msg}')
        return False, error_msg


def _send_multi(recipients: list, subject: str, body: str, is_html=False):
    """Send email to multiple recipients. Returns dict of {email: (success, msg)}."""
    results = {}
    for email in recipients:
        if isinstance(email, str) and email.strip():
            results[email] = _send(email.strip(), subject, body, is_html)
    successes = sum(1 for s, _ in results.values() if s)
    logger.info(f'Multi-send "{subject}": {successes}/{len(results)} delivered')
    return results


def test_connection():
    """Test email configuration"""
    logger.info('Testing email configuration...')
    
    if not MAIL_USER:
        logger.error('MAIL_USERNAME not set in .env')
        return False
    
    if not MAIL_PASS:
        logger.error('MAIL_PASSWORD not set in .env')
        return False
    
    logger.info(f'Testing with: {MAIL_USER}')
    
    success, msg = _send(
        MAIL_USER,
        'ClearGive Email System - Configuration Test',
        (
            'This is a test email from ClearGive.\n\n'
            'Your email configuration is working correctly!\n\n'
            'You can now receive:\n'
            '• Donation confirmations\n'
            '• Impact proof notifications\n'
            '• Verification updates\n\n'
            '— The ClearGive Team'
        )
    )
    
    if success:
        logger.info('Email test PASSED — system is ready!')
    else:
        logger.error(f'Email test FAILED — {msg}')
    
    return success


# ═══════════════════════════════════════════════════════════
# Email Templates (No Emojis)
# ═══════════════════════════════════════════════════════════

def donation_receipt(to_email, donor_id, block):
    """Send donation confirmation"""
    if not to_email:
        return False, "No email provided"
    
    body = f"""Hello,

Thank you for your generous donation to ClearGive!

--- DONATION DETAILS ---
Block Number       : #{block.index}
Amount Donated     : Rs {block.amount:,.0f}
Cause Category     : {block.cause}
Expected Impact    : {block.impact}
Organization       : {block.ngo_name or 'General Pool'}
Blockchain Hash    : {block.hash[:32]}...
Recorded Timestamp : {block.timestamp}

--- YOUR DONOR ID ---
Save this for record-keeping: {donor_id}

Use this ID to track your donation's impact at:
{BASE_URL}/dashboard

Every donation is recorded immutably on the blockchain and can be
independently verified for transparency and trust.

--- NEXT STEPS ---
1. Track your donation's progress in real-time
2. Receive updates when impact proofs are submitted
3. Get notified when donations are independently verified

Thank you for making a difference.

Best regards,
ClearGive - Transparent Charitable Giving
{BASE_URL}
"""
    
    return _send(to_email, 'Donation Confirmation - ClearGive', body)


def ngo_registered(to_email, ngo_name, ngo_id, cause):
    """NGO registration confirmation"""
    if not to_email or not ngo_name:
        return False, "Missing email or NGO name"
    
    body = f"""Welcome to ClearGive, {ngo_name}!

Your organization has been successfully registered.

--- REGISTRATION DETAILS ---
Organization ID    : {ngo_id}
Organization Name  : {ngo_name}
Primary Cause      : {cause}
Registration Date  : Now
Dashboard URL      : {BASE_URL}/login

--- GETTING STARTED ---
1. Log in to your NGO dashboard
2. Monitor incoming donations
3. Submit impact proofs when funds are utilized
4. View donation tracking and beneficiary reports

--- IMPORTANT ---
• Keep your credentials secure
• Proofs are reviewed by independent auditors
• All transactions are permanently recorded
• Public profile shows your impact transparently

Questions? Visit: {BASE_URL}

Welcome aboard!

Best regards,
ClearGive Team
"""
    
    return _send(to_email, 'NGO Registration Successful - ClearGive', body)


def proof_submitted(to_email, block):
    """Notify donor of submitted proof"""
    if not to_email or not block.proof:
        return False, "Missing email or proof"
    
    p = block.proof
    body = f"""Hello,

An organization has submitted an impact proof for your donation!

--- DONATION & PROOF DETAILS ---
Block Number       : #{block.index}
Original Donation  : Rs {block.amount:,.0f}
Cause              : {block.cause}
Organization       : {block.ngo_name}

Amount Utilized    : Rs {p.get('amount_spent', 0):,.0f}
Surplus Remaining  : Rs {p.get('surplus', 0):,.0f}
Beneficiaries Helped : {p.get('beneficiaries', 0)} people
Location           : {p.get('location', 'Not specified')}

Impact Description:
{p.get('description', 'No description provided')}

--- VERIFICATION STATUS ---
This proof is undergoing independent auditor review.
You will receive another notification once verification is complete.

Track this donation: {BASE_URL}/dashboard

Your transparency matters.

Best regards,
ClearGive Verification Team
"""
    
    return _send(to_email, 'Impact Proof Submitted - Your Donation', body)


def donation_verified(to_email, block):
    """Notify donor of verification"""
    if not to_email:
        return False, "No email provided"
    
    body = f"""Congratulations!

Your donation has been independently verified.

--- VERIFICATION DETAILS ---
Block Number       : #{block.index}
Donation Amount    : Rs {block.amount:,.0f}
Cause              : {block.cause}
Organization       : {block.ngo_name}
Status             : VERIFIED (Complete Audit Passed)
Verification Date  : Now

The impact proof submitted by the organization has passed
independent auditor review. Your funds have been confirmed
to have achieved their intended purpose.

View full details: {BASE_URL}/dashboard

This verification record is permanently stored on the blockchain
and cannot be altered or disputed.

Thank you for your trust.

Best regards,
ClearGive Audit Team
"""
    
    return _send(to_email, 'Donation Verified - ClearGive', body)


def ngo_withdrawal_status(to_email, ngo_name, withdrawal):
    """Notify NGO of withdrawal decision"""
    if not to_email:
        return False, "No email provided"
    
    status_text = 'APPROVED' if withdrawal.get('status') == 'approved' else 'REJECTED'
    
    body = f"""Dear {ngo_name},

Your withdrawal request has been reviewed.

--- WITHDRAWAL REQUEST ---
Request ID         : {withdrawal.get('withdrawal_id')}
Amount Requested   : Rs {withdrawal.get('amount', 0):,.0f}
Purpose            : {withdrawal.get('purpose', '')}
Status             : {status_text}

Reviewed by        : {withdrawal.get('reviewed_by', 'Auditor')}
Review Date        : Now

--- NOTES ---
{withdrawal.get('notes', 'No additional notes')}

Next Steps:
- Check your dashboard for latest information
- Contact support if you have questions

Best regards,
ClearGive Admin Team
"""
    
    return _send(to_email, f'Withdrawal {status_text} - ClearGive', body)