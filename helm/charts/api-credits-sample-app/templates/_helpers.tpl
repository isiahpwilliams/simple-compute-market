{{- define "api-credits-sample-app.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "api-credits-sample-app.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "api-credits-sample-app.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
The Service's name. It is not release-scoped: the local release's route
registers the gated application at `http://sample-app:8085`, the address the
API-credit deal scenario asserts, as the Compose stacks name it. Two releases in
one namespace would both claim it, so a namespace runs one sample app.
*/}}
{{- define "api-credits-sample-app.serviceName" -}}
sample-app
{{- end -}}

{{/*
The port the app listens on, which its image sets and the Service fixes.
*/}}
{{- define "api-credits-sample-app.port" -}}8085{{- end -}}

{{- define "api-credits-sample-app.selectorLabels" -}}
app.kubernetes.io/name: {{ include "api-credits-sample-app.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "api-credits-sample-app.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
{{ include "api-credits-sample-app.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "api-credits-sample-app.image" -}}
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

{{- define "api-credits-sample-app.configMapName" -}}
{{- printf "%s-settings" (include "api-credits-sample-app.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
Where the secrets are mounted; the settings naming them are derived from these,
so a setting and its mount cannot disagree.
*/}}
{{- define "api-credits-sample-app.credentialFile" -}}
{{- printf "/run/secrets/arkhai/%s/credential" .Chart.Name -}}
{{- end -}}
{{- define "api-credits-sample-app.adminKeyFile" -}}
{{- printf "/run/secrets/arkhai/%s/admin-key" .Chart.Name -}}
{{- end -}}

{{/*
The container's settings: `settings` with its `null` entries removed, then the
`_FILE` settings naming the mounted secrets. A values file's `null` removes what
it names whether or not Helm's merge removed it, since the umbrella or an
overlay supplies the entries.
*/}}
{{- define "api-credits-sample-app.settings" -}}
{{- $settings := dict -}}
{{- range $name, $value := (.Values.settings | default dict) -}}
  {{- if not (kindIs "invalid" $value) -}}
    {{- $_ := set $settings $name $value -}}
  {{- end -}}
{{- end -}}
{{- $_ := set $settings "APICREDITS_MIDDLEWARE_IDENTITY_CREDENTIAL_FILE" (include "api-credits-sample-app.credentialFile" .) -}}
{{- if .Values.adminKeySecret.name -}}
{{- $_ := set $settings "APICREDITS_MIDDLEWARE_ADMIN_KEY_FILE" (include "api-credits-sample-app.adminKeyFile" .) -}}
{{- end -}}
{{- toJson $settings -}}
{{- end -}}
