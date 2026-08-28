import logging
import requests
from datetime import datetime
from app.config import settings

logger = logging.getLogger("notifier")


def send_whatsapp_message(message: str) -> bool:
    """
    Sends a WhatsApp message by queuing it securely through the custom chADi Node.js gateway,
    and also forwards the event to the new Chadi Universal Core API.
    """
    # 1. Dispatch to Legacy WhatsApp Gateway
    api_key = getattr(settings, "CHADI_API_KEY", "").strip()
    phone = getattr(settings, "USER_PHONE_NUMBER", "").strip()

    if not api_key or not phone:
        logger.warning("[NOTIFIER] Missing CHADI_API_KEY or USER_PHONE_NUMBER in environment variables.")
    else:
        url = getattr(settings, "CHADI_API_URL", "http://localhost:3000/api/v1/sendmsg").strip()
        headers = {"x-api-key": api_key}
        params = {
            "channel": "whatsapp",
            "phone": phone,
            "msg": message,
            "timestamp": datetime.utcnow().isoformat(),
            "ttl": 1800,
        }
        print(f"[NOTIFIER] Routing WhatsApp notification via chADi Gateway to {phone}...")
        try:
            response = requests.get(url, headers=headers, params=params, timeout=25, verify=False)
            if response.status_code == 202:
                print("[NOTIFIER] Successfully queued WhatsApp message via chADi Gateway.")
            else:
                logger.error(f"[NOTIFIER] chADi Gateway rejected message. HTTP Status: {response.status_code}, Response: {response.text}")
                print(f"[WARNING] chADi notification failed (HTTP {response.status_code}): {response.text}")
        except Exception as e:
            logger.error(f"[NOTIFIER] Exception encountered connecting to chADi Gateway: {e}")
            print(f"[WARNING] chADi notification failed due to connection error: {e}")

    # 2. Dispatch to Chadi Universal API (Mobile App)
    univ_url = getattr(settings, "CHADI_UNIVERSAL_API_URL", "").strip()
    univ_key = getattr(settings, "CHADI_UNIVERSAL_API_KEY", "").strip()
    
    if univ_url and univ_key:
        print("[NOTIFIER] Routing event to Chadi Universal API...")
        try:
            # Check if this is an actionable trade setup based on message content
            is_actionable = "ACTIONABLE" in message or "BUY CALL" in message or "SELL PUT" in message or "EXECUTION" in message.upper()
            
            payload = {
                "event_type": "TRADE_SIGNAL",
                "source": "options_predictions",
                "payload": {
                    "app_id": "options_predictions",
                    "title": "Options Trade Engine",
                    "body": message,
                    "action_required": is_actionable
                }
            }
            
            headers = {
                "x-api-key": univ_key,
                "Content-Type": "application/json"
            }
            
            resp = requests.post(univ_url, json=payload, headers=headers, timeout=25)
            if resp.status_code in [200, 201, 202]:
                print("[NOTIFIER] Successfully sent to Chadi Universal API.")
            else:
                print(f"[WARNING] Chadi Universal API rejected message: HTTP {resp.status_code} - {resp.text}")
        except Exception as e:
            print(f"[WARNING] Chadi Universal notification failed: {e}")

    return True
