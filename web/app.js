el("btnTestConn").addEventListener("click", async () => {
  await saveConfigSilent();
  showToast("⏳ در حال بررسی اتصال... لطفاً صبر کنید (تا ۲۰ ثانیه)", 60000);
  try {
    const res = await apiCall("test_connection", "/api/test");
    showToast(res.message || "تست انجام شد", 8000);
  } catch (e) {
    showToast(`❌ خطای غیرمنتظره در تست: ${e}`, 8000);
  }
});