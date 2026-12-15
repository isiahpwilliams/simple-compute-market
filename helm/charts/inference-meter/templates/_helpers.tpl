{{- define "inference-meter.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "inference-meter.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "inference-meter.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "inference-meter.selectorLabels" -}}
app.kubernetes.io/name: {{ include "inference-meter.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "inference-meter.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "inference-meter.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/*
Labels for this chart's Helm test pod. Every workload selector in the release
requires app.kubernetes.io/name, so a test pod carries the release's other
labels but never that one: selecting a workload's pods by its selector, as
`kubectl logs -l` or `kubectl logs deploy/...` does, never returns a test pod.
*/}}
{{- define "inference-meter.testLabels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: test
{{- end -}}

{{- define "inference-meter.image" -}}
{{- $global := .Values.global | default dict -}}
{{- $repository := .Values.image.repository | default $global.imageRepository -}}
{{- $name := .Values.image.name -}}
{{- if $repository -}}
{{- $name = printf "%s/%s" $repository $name -}}
{{- end -}}
{{- if .Values.image.digest -}}
{{- printf "%s@%s" $name .Values.image.digest -}}
{{- else -}}
{{- printf "%s:%s" $name (required "inference-meter image.tag is required" .Values.image.tag) -}}
{{- end -}}
{{- end -}}

{{- define "inference-meter.configMapName" -}}
{{- printf "%s-config" (include "inference-meter.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
Where the files the meter reads are mounted. One volume holds every credential,
so each path the profile names is a path of that volume below one mount, and a
setting and its file cannot disagree. A route's file is named by a hash of the
route's identity, which need not be a valid file name.
*/}}
{{- define "inference-meter.configDirectory" -}}/app/config{{- end -}}
{{- define "inference-meter.secretsDirectory" -}}/run/secrets/arkhai/inference-meter{{- end -}}
{{- define "inference-meter.credentialPath" -}}credential{{- end -}}
{{- define "inference-meter.upstreamCredentialPath" -}}
{{- printf "upstream/%s" (sha256sum .) -}}
{{- end -}}

{{/*
A values file's `null` removes what it names, whether or not Helm's merge removed
it: a parent's `null` for a subchart is dropped only where the subchart's own
defaults define the key, and the umbrella or an overlay supplies `config`'s keys
and `routes`' entries. So the chart reads both with every `null` removed.

`inference-meter.dropNulls`: remove, in place, every key whose value is `null`
from the mapping `.`, at every depth, inside list elements too; a `null` list
element stays.
*/}}
{{- define "inference-meter.dropNulls" -}}
{{- if kindIs "map" . -}}
  {{- range $key, $value := . -}}
    {{- if kindIs "invalid" $value -}}
      {{- $_ := unset $ $key -}}
    {{- else -}}
      {{- include "inference-meter.dropNulls" $value -}}
    {{- end -}}
  {{- end -}}
{{- else if kindIs "slice" . -}}
  {{- range $item := . -}}
    {{- include "inference-meter.dropNulls" $item -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
The routes the release states, keyed by route identity, with every `null`
removed, as JSON for fromJson. Refused here, since every template reading the
routes reads them through this: no route at all, which the meter cannot start
with, and a route whose `credentialSecret` lacks its name or its key, which read
as naming none would send its model server unauthenticated requests.
*/}}
{{- define "inference-meter.routes" -}}
{{- $routes := deepCopy (.Values.routes | default dict) -}}
{{- include "inference-meter.dropNulls" $routes -}}
{{- if not $routes -}}
  {{- fail "inference-meter routes is required: state at least one route" -}}
{{- end -}}
{{- range $id, $route := $routes -}}
  {{- if hasKey $route "credentialSecret" -}}
    {{- range $field := list "name" "key" -}}
      {{- if not (get $route.credentialSecret $field) -}}
        {{- fail (printf "inference-meter routes.%s.credentialSecret.%s is required" $id $field) -}}
      {{- end -}}
    {{- end -}}
  {{- end -}}
{{- end -}}
{{- toJson $routes -}}
{{- end -}}

{{/*
The key under which `config` states its authority section, or `authority` where
it states none. The meter lower-cases its keys, so the section counts in any
spelling, and one stated in two would be merged in an order nobody chose.
Argument: the configuration, nulls removed.
*/}}
{{- define "inference-meter.authorityKey" -}}
{{- $found := "" -}}
{{- range $key, $_ := . -}}
  {{- if eq (lower $key) "authority" -}}
    {{- if $found -}}
      {{- fail (printf "inference-meter config states both %q and %q; state one" $found $key) -}}
    {{- end -}}
    {{- $found = $key -}}
  {{- end -}}
{{- end -}}
{{- $found | default "authority" -}}
{{- end -}}

{{/*
The meter's profile, config-production.yml: `config` with its `null` keys
removed, the signing credential's path in its authority section, and the routes
as the list the meter reads, in the order of their identities. Written as JSON,
which YAML reads with every string kept a string, so a hex identifier is not
read as an integer.
*/}}
{{- define "inference-meter.profile" -}}
{{- $secrets := include "inference-meter.secretsDirectory" . -}}
{{- $config := deepCopy (.Values.config | default dict) -}}
{{- include "inference-meter.dropNulls" $config -}}
{{- $authorityKey := include "inference-meter.authorityKey" $config -}}
{{- $authority := get $config $authorityKey | default dict -}}
{{- $_ := set $authority "identity_credential_file" (printf "%s/%s" $secrets (include "inference-meter.credentialPath" .)) -}}
{{- $_ := set $config $authorityKey $authority -}}
{{- $routes := list -}}
{{- range $id, $stated := include "inference-meter.routes" . | fromJson -}}
  {{- $route := set (omit $stated "credentialSecret") "route_id" $id -}}
  {{- if hasKey $stated "credentialSecret" -}}
    {{- $_ := set $route "upstream_credential_file" (printf "%s/%s" $secrets (include "inference-meter.upstreamCredentialPath" $id)) -}}
  {{- end -}}
  {{- $routes = append $routes $route -}}
{{- end -}}
{{- $_ := set $config "routes" $routes -}}
{{- toPrettyJson $config -}}
{{- end -}}
