"""A stand-in for Google's servers with the same addresses and answer formats as the real ones."""

import base64
import json
from urllib.parse import parse_qs

import httpx


def id_token(sub, email):
    part = base64.urlsafe_b64encode(json.dumps({"sub": sub, "email": email}).encode()).rstrip(b"=").decode()
    return f"x.{part}.x"


class FakeGoogle:
    def __init__(self):
        self.calls = []          # (method, url, headers, body)
        self.revoked = False     # True: the customer removed our access in their Google account
        self.scope = "openid email {asked}"
        self.asked = ""          # the scope of the sign-in in progress
        self.answers = {}        # part of an address -> (status, body), to play a problem

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.answer))

    def asked_of(self, part):
        return [c for c in self.calls if part in c[1]]

    def answer(self, request):
        url = str(request.url)
        raw = request.content.decode()
        self.calls.append((request.method, url, request.headers, raw))
        for part, (status, body) in self.answers.items():
            if part in url:
                return httpx.Response(status, json=body)
        if "oauth2.googleapis.com/token" in url:
            return self._token({k: v[0] for k, v in parse_qs(raw).items()})
        if "oauth2.googleapis.com/revoke" in url:
            return httpx.Response(200, json={})
        if request.headers.get("authorization") != "Bearer access":
            return httpx.Response(401, json={"error": {"message": "bad token"}})
        return httpx.Response(200, json=self._data(url, json.loads(raw) if raw else {}))

    def _token(self, form):
        if form["grant_type"] == "refresh_token":
            if self.revoked or form["refresh_token"] != "refresh":
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "access", "expires_in": 3600})
        if form["grant_type"] == "authorization_code":
            if form["code"] != "good-code" or not form.get("code_verifier"):
                return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Malformed code"})
            return httpx.Response(200, json={
                "access_token": "access", "expires_in": 3600, "refresh_token": "refresh",
                "scope": self.scope.format(asked=self.asked), "id_token": id_token("g-1", "owner@example.com")})
        return httpx.Response(200, json={"access_token": "access"})

    def _data(self, url, body):
        if "accountSummaries" in url:
            return {"accountSummaries": [{"displayName": "My company", "propertySummaries": [
                {"property": "properties/123456", "displayName": "Main website"}]}]}
        if ":runReport" in url:
            names = {"date": None, "sessionDefaultChannelGroup": ["Organic Search", "Direct"], "deviceCategory": ["mobile", "desktop"],
                     "country": ["India", "France"], "landingPage": ["/", "/shop"]}
            asked = [d["name"] for d in body["dimensions"]]
            rows = [{"dimensionValues": [{"value": f"202612{day:02d}" if d == "date" else names[d][i]} for d in asked],
                     "metricValues": [{"value": str(v)} for v in (10 + day + i, 5 + day, 30 + day, i)]}
                    for day in range(1, 15) for i in (0, 1)]
            return {"rowCount": len(rows), "rows": rows}
        if url.endswith("/v3/sites"):
            return {"siteEntry": [{"siteUrl": "sc-domain:example.com", "permissionLevel": "siteOwner"},
                                  {"siteUrl": "https://other.com/", "permissionLevel": "siteUnverifiedUser"}]}
        if "searchAnalytics" in url:
            return {"rows": [{"keys": ["2026-12-01", "pens"], "clicks": 10, "impressions": 100, "position": 2},
                             {"keys": ["2026-12-02", "books"], "clicks": 0, "impressions": 300, "position": 10}]}
        if "listAccessibleCustomers" in url:
            return {"resourceNames": ["customers/1111111111", "customers/2222222222"]}
        if "googleAds:search" in url:
            return self._ads(url, body)
        if url.endswith("/tagmanager/v2/accounts"):
            return {"account": [{"path": "accounts/1", "name": "Company"}]}
        if url.endswith("/containers"):
            return {"container": [{"path": "accounts/1/containers/2", "name": "example.com", "publicId": "GTM-ABC"}]}
        if "versions:live" in url:
            return {"containerVersionId": "7", "name": "Winter sale", "tag": [
                {"name": "GA4", "type": "googtag", "firingTriggerId": ["2147479573"]},
                {"name": "Lead", "type": "awct", "firingTriggerId": ["5"], "paused": True},
                {"name": "Old", "type": "html"}, {"name": "Chat", "type": "cvt_1_2", "firingTriggerId": ["5"]}],
                "trigger": [{"triggerId": "5", "name": "Form sent", "type": "formSubmission"}],
                "variable": [{"name": "Price", "type": "v"}]}
        raise AssertionError(f"Unexpected address: {url}")

    @staticmethod
    def _ads(url, body):
        if "FROM customer_client" in body["query"]:
            if "1111111111" in url:  # a manager account with one client below it
                return {"results": [{"customerClient": {"id": "1111111111", "descriptiveName": "Agency", "manager": True}},
                                    {"customerClient": {"id": "3333333333", "descriptiveName": "Client shop"}}]}
            return {"results": [{"customerClient": {"id": "2222222222", "descriptiveName": "Own shop"}}]}
        if body.get("pageToken") == "next":
            days, more = range(8, 15), {}
        else:
            days, more = range(1, 8), {"nextPageToken": "next"}
        return {**more, "results": [{
            "segments": {"date": f"2026-12-{day:02d}", "device": "MOBILE"}, "customer": {"currencyCode": "INR"},
            "campaign": {"name": name, "status": "ENABLED", "advertisingChannelType": "PERFORMANCE_MAX"},
            "adGroup": {"name": "Group"}, "adGroupCriterion": {"keyword": {"text": "PENS", "matchType": "BROAD"}},
            "searchTermView": {"searchTerm": "cheap pens"},
            # Google sends big numbers as text, and leaves out zeros
            "metrics": {"impressions": "1000", "clicks": "50", "costMicros": "25500000", **({"conversions": 2.5} if name == "Brand" else {})},
        } for day in days for name in ("Brand", "Sale_2026")]}
