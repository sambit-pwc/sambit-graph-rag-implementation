#!/usr/bin/env bash
# UNTESTED TEMPLATE: no Azure subscription was available when this was written.
# Deploys the container to Azure Container Apps with Blob + Cosmos + Redis settings.
set -euo pipefail
RG=${RG:-rg-graphrag}; LOC=${LOC:-eastus}; ENV=${ENV:-graphrag-env}; APP=${APP:-graphrag-api}; ACR=${ACR:?set ACR name}
az group create -n "$RG" -l "$LOC"
az acr build -r "$ACR" -t graphrag:latest .
az containerapp env create -n "$ENV" -g "$RG" -l "$LOC"
az containerapp create -n "$APP" -g "$RG" --environment "$ENV" --image "$ACR.azurecr.io/graphrag:latest" \
  --registry-server "$ACR.azurecr.io" --target-port 8000 --ingress external \
  --min-replicas 2 --max-replicas 20 --scale-rule-name http --scale-rule-type http --scale-rule-http-concurrency 60 \
  --env-vars STORAGE_BACKEND=azure GROQ_API_KEY=secretref:groq REDIS_URL=secretref:redis \
             AZURE_STORAGE_CONNECTION_STRING=secretref:blob COSMOS_ENDPOINT="$COSMOS_ENDPOINT" COSMOS_KEY=secretref:cosmos
az containerapp show -n "$APP" -g "$RG" --query properties.configuration.ingress.fqdn -o tsv
