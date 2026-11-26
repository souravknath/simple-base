$ErrorActionPreference = "Stop"

Write-Host "Building browserstack-base:latest..." -ForegroundColor Cyan
docker build -t browserstack-base:latest ./browser-images/base

Write-Host "Building browserstack-chrome:latest..." -ForegroundColor Cyan
docker build -t browserstack-chrome:latest ./browser-images/chrome

Write-Host "Building browserstack-firefox:latest..." -ForegroundColor Cyan
docker build -t browserstack-firefox:latest ./browser-images/firefox

Write-Host "Building browserstack-edge:latest..." -ForegroundColor Cyan
docker build -t browserstack-edge:latest ./browser-images/edge

Write-Host "All browser images (base, chrome, firefox, edge) built successfully!" -ForegroundColor Green
