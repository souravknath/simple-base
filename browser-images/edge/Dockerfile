FROM browserstack-base:latest

USER root

RUN install -d -m 0755 /etc/apt/keyrings \
    && wget -q -O - https://packages.microsoft.com/keys/microsoft.asc \
       | gpg --dearmor -o /etc/apt/keyrings/microsoft-edge.gpg \
    && echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/microsoft-edge.gpg] https://packages.microsoft.com/repos/edge stable main" \
       > /etc/apt/sources.list.d/microsoft-edge.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends microsoft-edge-stable \
    && rm -rf /var/lib/apt/lists/*

COPY start-browser.sh /usr/local/bin/start-browser.sh
RUN sed -i 's/\r$//' /usr/local/bin/start-browser.sh && chmod +x /usr/local/bin/start-browser.sh

USER browser
