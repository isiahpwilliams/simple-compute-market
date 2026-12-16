{{- define "inference-model-stub.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
The Deployment's and the Service's name. A meter's route names the Service as its
model server, so nothing needs it fixed across releases.
*/}}
{{- define "inference-model-stub.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "inference-model-stub.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
The port the stub listens on, which its image sets and the Service fixes.
*/}}
{{- define "inference-model-stub.port" -}}8000{{- end -}}

{{- define "inference-model-stub.selectorLabels" -}}
app.kubernetes.io/name: {{ include "inference-model-stub.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "inference-model-stub.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "inference-model-stub.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "inference-model-stub.image" -}}
{{- $repository := .Values.image.repository | default ((.Values.global | default dict).imageRepository | default "") -}}
{{- $name := .Values.image.name -}}
{{- if $repository -}}
{{- $name = printf "%s/%s" $repository $name -}}
{{- end -}}
{{- if .Values.image.digest -}}
{{- printf "%s@%s" $name .Values.image.digest -}}
{{- else -}}
{{- printf "%s:%s" $name .Values.image.tag -}}
{{- end -}}
{{- end -}}

{{/*
Where the control token is mounted; the setting naming it is derived from this,
so the two cannot disagree.
*/}}
{{- define "inference-model-stub.controlTokenFile" -}}
{{- printf "/run/secrets/arkhai/%s/control-token" .Chart.Name -}}
{{- end -}}

{{- define "inference-model-stub.configMapName" -}}
{{- printf "%s-settings" (include "inference-model-stub.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}
