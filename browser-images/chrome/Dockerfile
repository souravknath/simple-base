FROM browserstack-base:latest

USER root

RUN install -d -m 0755 /etc/apt/keyrings \
    && wget -q -O - https://dl.google.com/linux/linux_signing_key.pub \
       | gpg --dearmor -o /etc/apt/keyrings/google-chrome.gpg \
    && echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/google-chrome.gpg] http://dl.google.com/linux/chrome/deb/ stable main" \
       > /etc/apt/sources.list.d/google-chrome.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends google-chrome-stable \
    && rm -rf /var/lib/apt/lists/*

COPY start-browser.sh /usr/local/bin/start-browser.sh
RUN sed -i 's/\r$//' /usr/local/bin/start-browser.sh && chmod +x /usr/local/bin/start-browser.sh

USER browser
