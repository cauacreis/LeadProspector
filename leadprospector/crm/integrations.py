import httpx
from typing import Optional
from loguru import logger


class HubSpotIntegration:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.hubapi.com"
        self.headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    async def create_contact(self, lead_data: dict) -> Optional[str]:
        url = f"{self.base_url}/crm/v3/objects/contacts"
        properties = {
            "email": lead_data.get("email"),
            "firstname": lead_data.get("first_name"),
            "lastname": lead_data.get("last_name"),
            "company": lead_data.get("company"),
            "jobtitle": lead_data.get("title"),
            "phone": lead_data.get("phone"),
            "website": lead_data.get("company_domain"),
        }
        properties = {k: v for k, v in properties.items() if v}

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, headers=self.headers, json={"properties": properties})
                if resp.status_code == 201:
                    return resp.json().get("id")
            except Exception as e:
                logger.error(f"HubSpot create contact failed: {e}")
        return None

    async def update_contact(self, contact_id: str, properties: dict) -> bool:
        url = f"{self.base_url}/crm/v3/objects/contacts/{contact_id}"
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.patch(url, headers=self.headers, json={"properties": properties})
                return resp.status_code == 200
            except Exception as e:
                logger.error(f"HubSpot update contact failed: {e}")
        return False

    async def create_deal(self, lead_data: dict, pipeline: str = "default", stage: str = "appointmentscheduled") -> Optional[str]:
        url = f"{self.base_url}/crm/v3/objects/deals"
        properties = {
            "dealname": f"{lead_data.get('company', 'Lead')} - {lead_data.get('first_name', '')}",
            "amount": str(lead_data.get("estimated_value", 0)),
            "dealstage": stage,
            "pipeline": pipeline,
        }
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, headers=self.headers, json={"properties": properties})
                if resp.status_code == 201:
                    return resp.json().get("id")
            except Exception as e:
                logger.error(f"HubSpot create deal failed: {e}")
        return None


class PipedriveIntegration:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.pipedrive.com/v1"

    async def create_person(self, lead_data: dict) -> Optional[int]:
        url = f"{self.base_url}/persons"
        params = {"api_token": self.api_key}
        data = {
            "name": f"{lead_data.get('first_name', '')} {lead_data.get('last_name', '')}".strip(),
            "email": [{"value": lead_data.get("email"), "primary": True}] if lead_data.get("email") else [],
            "phone": [{"value": lead_data.get("phone"), "primary": True}] if lead_data.get("phone") else [],
            "org_id": None,
        }

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, params=params, json=data)
                if resp.status_code == 201:
                    return resp.json().get("data", {}).get("id")
            except Exception as e:
                logger.error(f"Pipedrive create person failed: {e}")
        return None

    async def create_organization(self, lead_data: dict) -> Optional[int]:
        url = f"{self.base_url}/organizations"
        params = {"api_token": self.api_key}
        data = {"name": lead_data.get("company")}
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, params=params, json=data)
                if resp.status_code == 201:
                    return resp.json().get("data", {}).get("id")
            except Exception as e:
                logger.error(f"Pipedrive create org failed: {e}")
        return None

    async def create_deal(self, lead_data: dict, person_id: int, org_id: int = None) -> Optional[int]:
        url = f"{self.base_url}/deals"
        params = {"api_token": self.api_key}
        data = {
            "title": f"{lead_data.get('company', 'Lead')} - {lead_data.get('first_name', '')}",
            "value": lead_data.get("estimated_value", 0),
            "person_id": person_id,
            "org_id": org_id,
        }
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, params=params, json=data)
                if resp.status_code == 201:
                    return resp.json().get("data", {}).get("id")
            except Exception as e:
                logger.error(f"Pipedrive create deal failed: {e}")
        return None


class CRMIntegrations:
    def __init__(self):
        self.hubspot: Optional[HubSpotIntegration] = None
        self.pipedrive: Optional[PipedriveIntegration] = None

    def configure(self, hubspot_key: str = None, pipedrive_key: str = None):
        if hubspot_key:
            self.hubspot = HubSpotIntegration(hubspot_key)
        if pipedrive_key:
            self.pipedrive = PipedriveIntegration(pipedrive_key)

    async def sync_lead(self, lead_data: dict, crm_type: str = "all"):
        results = {}
        if crm_type in ["all", "hubspot"] and self.hubspot:
            contact_id = await self.hubspot.create_contact(lead_data)
            if contact_id:
                deal_id = await self.hubspot.create_deal(lead_data)
                results["hubspot"] = {"contact_id": contact_id, "deal_id": deal_id}

        if crm_type in ["all", "pipedrive"] and self.pipedrive:
            org_id = await self.pipedrive.create_organization(lead_data)
            person_id = await self.pipedrive.create_person(lead_data)
            if person_id:
                deal_id = await self.pipedrive.create_deal(lead_data, person_id, org_id)
                results["pipedrive"] = {"person_id": person_id, "org_id": org_id, "deal_id": deal_id}

        return results


crm_integrations = CRMIntegrations()