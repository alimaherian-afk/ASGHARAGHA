def test_connection(self) -> dict:
    import concurrent.futures

    results = []
    groq_key = (self.cfg.get("groq_api_key") or "").strip()
    gem_key = (self.cfg.get("api_key") or "").strip()
    cfg_snapshot = dict(self.cfg)

    def _check_groq():
        _, data = http_json_request(
            "GET",
            "https://api.groq.com/openai/v1/models",
            cfg_snapshot,
            extra_headers={"Authorization": f"Bearer {groq_key}"},
            timeout=8,
        )
        return len(data.get("data") or [])

    def _check_gemini():
        q = urllib.parse.urlencode({"key": gem_key})
        url = f"https://generativelanguage.googleapis.com/v1beta/models?{q}"
        _, data = http_json_request("GET", url, cfg_snapshot, timeout=8)
        return len(data.get("models") or [])

    ex = concurrent.futures.ThreadPoolExecutor(max_workers=2)
    try:
        futures = {}
        if groq_key:
            futures["groq"] = ex.submit(_check_groq)
        if gem_key:
            futures["gemini"] = ex.submit(_check_gemini)

        if futures:
            done, _ = concurrent.futures.wait(
                list(futures.values()),
                timeout=15,
                return_when=concurrent.futures.ALL_COMPLETED,
            )
        else:
            done = set()

        if "groq" in futures:
            f = futures["groq"]
            if f in done:
                try:
                    cnt = f.result()
                    results.append(f"✅ Groq متصل است ({cnt} مدل آماده)")
                except Exception as e:
                    results.append(f"❌ خطای Groq: {e}")
            else:
                results.append("❌ Groq: تایم‌اوت شد (اتصال / VPN / پروکسی را بررسی کنید)")
        else:
            results.append("⚠️ کلید Groq وارد نشده است")

        if "gemini" in futures:
            f = futures["gemini"]
            if f in done:
                try:
                    cnt = f.result()
                    results.append(f"✅ Gemini متصل است ({cnt} مدل)")
                except Exception as e:
                    results.append(f"❌ خطای Gemini: {e}")
            else:
                results.append("❌ Gemini: تایم‌اوت شد (اتصال / VPN / پروکسی را بررسی کنید)")
        else:
            results.append("ℹ️ کلید Gemini وارد نشده (اختیاری)")
    finally:
        ex.shutdown(wait=False)

    return {"ok": True, "message": "\n".join(results)}