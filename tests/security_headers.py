"""Use complete Playwright response headers, including native PDF navigation."""
def security_headers(response):
    return response.all_headers()
