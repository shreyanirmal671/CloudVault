{{/* Chart name. */}}
{{- define "cloudvault.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/* Fully qualified app name. */}}
{{- define "cloudvault.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{- define "cloudvault.backendName" -}}
{{- printf "%s-backend" (include "cloudvault.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "cloudvault.frontendName" -}}
{{- printf "%s-frontend" (include "cloudvault.fullname" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/* Labels that never take part in selectors. */}}
{{- define "cloudvault.commonLabels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/* Labels for resource metadata. */}}
{{- define "cloudvault.labels" -}}
{{ include "cloudvault.commonLabels" . }}
app.kubernetes.io/name: {{ include "cloudvault.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/* Selector labels for one component (pass a dict with "ctx" and "component"). */}}
{{- define "cloudvault.selectorLabels" -}}
app.kubernetes.io/name: {{ include "cloudvault.name" .ctx }}
app.kubernetes.io/instance: {{ .ctx.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end }}

{{- define "cloudvault.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "cloudvault.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{- define "cloudvault.secretName" -}}
{{- if .Values.backend.secret.existingSecret }}
{{- .Values.backend.secret.existingSecret }}
{{- else if .Values.backend.secret.data }}
{{- printf "%s-secret" (include "cloudvault.fullname" .) }}
{{- end }}
{{- end }}

{{/* Fail early on combinations that cannot work. */}}
{{- define "cloudvault.validate" -}}
{{- $storage := .Values.backend.config.STORAGE_BACKEND | default "local" }}
{{- if and .Values.autoscaling.enabled (eq $storage "local") }}
{{- fail "autoscaling.enabled needs backend.config.STORAGE_BACKEND=aws: local storage cannot be shared between pods" }}
{{- end }}
{{- if and (eq $storage "local") (gt (int .Values.backend.replicaCount) 1) }}
{{- fail "backend.replicaCount > 1 needs backend.config.STORAGE_BACKEND=aws" }}
{{- end }}
{{- if and (eq $storage "aws") (or (not .Values.backend.config.S3_BUCKET) (not .Values.backend.config.DYNAMODB_TABLE)) }}
{{- fail "STORAGE_BACKEND=aws needs backend.config.S3_BUCKET and backend.config.DYNAMODB_TABLE" }}
{{- end }}
{{- if and (eq (.Values.backend.config.AUTH_MODE | default "dev") "cognito") (or (not .Values.backend.config.COGNITO_USER_POOL_ID) (not .Values.backend.config.COGNITO_APP_CLIENT_ID)) }}
{{- fail "AUTH_MODE=cognito needs backend.config.COGNITO_USER_POOL_ID and backend.config.COGNITO_APP_CLIENT_ID" }}
{{- end }}
{{- end }}
