# import requests
# import logging
# from app.models.fintech import LoanApplication
# from app.core.config import settings

# logger = logging.getLogger(__name__)

# def notify_b2c_app(loan: LoanApplication):
#     """
#     Sends status update to B2C Portal.
#     Called when CRM stage changes.
#     """
#     if loan.source_app != "b2c_app" or not loan.b2c_application_id:
#         return # B2C app se aaya hi nahi, skip.

#     B2C_WEBHOOK_URL = settings.B2C_WEBHOOK_URL # .env me add karo

#     payload = {
#         "b2c_application_id": loan.b2c_application_id,
#         "crm_application_number": loan.application_number,
#         "status": loan.stage.value,
#         "approved_amount": loan.approved_amount,
#         "rejection_reason": loan.rejection_reason,
#         "updated_at": loan.stage_updated_at.isoformat() if loan.stage_updated_at else None,
#     }

#     try:
#         # Timeout 5 sec, taaki CRM hang na ho
#         requests.post(
#             B2C_WEBHOOK_URL, 
#             json=payload, 
#             headers={"X-Source": "DigiCRM"}, 
#             timeout=5
#         )
#         logger.info(f"✅ B2C Notified for Loan {loan.application_number}")
#     except Exception as e:
#         logger.error(f"❌ B2C Webhook Failed for Loan {loan.application_number}: {str(e)}")
#         # Optionally: Celery/Background task me retry ke liye queue karo


import requests
import logging
from app.models.fintech import LoanApplication
from app.core.config import settings

logger = logging.getLogger(__name__)

def notify_b2c_app(loan: LoanApplication):
    """
    Sends status update to B2C Portal.
    Called when CRM stage changes.
    """
    if loan.source_app != "b2c_app" or not loan.b2c_application_id:
        return # B2C app se aaya hi nahi, skip.

    B2C_WEBHOOK_URL = settings.B2C_WEBHOOK_URL # .env me add karo
    B2C_WEBHOOK_KEY = settings.B2C_WEBHOOK_KEY # .env me add karo (same as CRM_INBOUND_API_KEY in Digi Loans .env)

    payload = {
        "b2c_application_id": loan.b2c_application_id,
        "crm_application_number": loan.application_number,
        "status": loan.stage.value,
        # Decimal is not JSON serializable, so convert it to float
        "approved_amount": float(loan.approved_amount) if loan.approved_amount is not None else None,
        "rejection_reason": loan.rejection_reason,
        "updated_at": loan.stage_updated_at.isoformat() if loan.stage_updated_at else None,
    }

    try:
        # Timeout 5 sec, taaki CRM hang na ho
        resp = requests.post(
            B2C_WEBHOOK_URL,
            json=payload,
            headers={"X-Source": "DigiCRM", "X-API-Key": B2C_WEBHOOK_KEY},
            timeout=5
        )
        if resp.status_code >= 300:
            logger.error(f"❌ B2C Webhook rejected for Loan {loan.application_number}: {resp.status_code} {resp.text[:200]}")
            return
        logger.info(f"✅ B2C Notified for Loan {loan.application_number}")
    except Exception as e:
        logger.error(f"❌ B2C Webhook Failed for Loan {loan.application_number}: {str(e)}")
        # Optionally: Celery/Background task me retry ke liye queue karo