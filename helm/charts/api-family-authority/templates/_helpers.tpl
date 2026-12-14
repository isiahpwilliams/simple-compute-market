{{/*
Under an alias of the umbrella chart the alias is the chart's name, so each
domain's authority, and every object it renders, is named for its alias.
*/}}
{{- define "api-family-authority.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "api-family-authority.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "api-family-authority.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "api-family-authority.selectorLabels" -}}
app.kubernetes.io/name: {{ include "api-family-authority.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "api-family-authority.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "api-family-authority.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/*
Labels for this chart's Helm test pod. Every workload selector in the release
requires app.kubernetes.io/name, so a test pod carries the release's other
labels but never that one: selecting a workload's pods by its selector, as
`kubectl logs -l` or `kubectl logs deploy/...` does, never returns a test pod.
*/}}
{{- define "api-family-authority.testLabels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: test
{{- end -}}

{{- define "api-family-authority.image" -}}
{{- $global := .Values.global | default dict -}}
{{- $repository := .Values.image.repository | default $global.imageRepository -}}
{{- $name := .Values.image.name -}}
{{- if $repository -}}
{{- $name = printf "%s/%s" $repository $name -}}
{{- end -}}
{{- if .Values.image.digest -}}
{{- printf "%s@%s" $name .Values.image.digest -}}
{{- else -}}
{{- printf "%s:%s" $name (required (printf "%s image.tag is required" .Chart.Name) .Values.image.tag) -}}
{{- end -}}
{{- end -}}

{{/*
The port the container, its probes and the Service share, which the alias
states.
*/}}
{{- define "api-family-authority.port" -}}
{{- required (printf "%s port is required" .Chart.Name) .Values.port | int -}}
{{- end -}}

{{/*
A command the alias states, as a JSON list for the container's `command`; a
release stating none is refused, naming the value.
Argument: dict with `root` and `name` (`migrate` or `serve`).
*/}}
{{- define "api-family-authority.command" -}}
{{- $command := index (.root.Values.commands | default dict) .name | default list -}}
{{- if not $command -}}
{{- fail (printf "%s commands.%s is required" .root.Chart.Name .name) -}}
{{- end -}}
{{- toJson $command -}}
{{- end -}}

{{- define "api-family-authority.pvcName" -}}
{{- if .Values.persistence.existingClaim -}}
{{- .Values.persistence.existingClaim -}}
{{- else -}}
{{- printf "%s-data" (include "api-family-authority.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "api-family-authority.configMapName" -}}
{{- printf "%s-config" (include "api-family-authority.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
Where the files the service reads are mounted. The profile names the
credential's and the route document's paths, derived from these, so a setting
and its mount cannot disagree.
*/}}
{{- define "api-family-authority.configDirectory" -}}/app/config{{- end -}}
{{- define "api-family-authority.credentialFile" -}}
{{- printf "/run/secrets/arkhai/%s/credential" .Chart.Name -}}
{{- end -}}
{{- define "api-family-authority.routesFile" -}}/etc/arkhai/routes/route-definitions.yaml{{- end -}}

{{/*
A values file's `null` removes what it names, whether or not Helm's merge removed
it: a parent's `null` for a subchart is dropped only where the subchart's own
defaults define the key, and the umbrella or an overlay supplies `config`'s keys
and `routes`' entries. So the chart reads both with every `null` removed.

`api-family-authority.dropNulls`: remove, in place, every key whose value is
`null` from the mapping `.`, at every depth, inside list elements too; a `null`
list element stays.
*/}}
{{- define "api-family-authority.dropNulls" -}}
{{- if kindIs "map" . -}}
  {{- range $key, $value := . -}}
    {{- if kindIs "invalid" $value -}}
      {{- $_ := unset $ $key -}}
    {{- else -}}
      {{- include "api-family-authority.dropNulls" $value -}}
    {{- end -}}
  {{- end -}}
{{- else if kindIs "slice" . -}}
  {{- range $item := . -}}
    {{- include "api-family-authority.dropNulls" $item -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
The routes, keyed by route identity, with every `null` removed, as JSON for
fromJson. A route set to `null` is gone from the document; the authority keeps
it as it was, since a route the document stops naming is kept.
*/}}
{{- define "api-family-authority.routes" -}}
{{- $routes := deepCopy (.Values.routes | default dict) -}}
{{- include "api-family-authority.dropNulls" $routes -}}
{{- toJson $routes -}}
{{- end -}}

{{/*
One route-definitions entry, as a JSON object on one line: its key as
`route_id`, then `capacity`, then every other field as given.

`capacity.units` is written as a bare integer literal from the decimal digit
string the values schema admits: the authority validates each entry strictly, so
a quoted number is refused, and an integer passed through Helm's numbers would
lose its digits above 2^53, as each passes through a float. The schema admits
only digits without a leading zero, which every YAML loader reads as the same
decimal integer.
Argument: dict with `id` and `route`.
*/}}
{{- define "api-family-authority.routeEntry" -}}
{{- $route := deepCopy .route -}}
{{- $fields := list (printf "\"route_id\":%s" (toJson .id)) -}}
{{- if hasKey $route "capacity" -}}
  {{- $capacity := deepCopy (get $route "capacity") -}}
  {{- $capacityFields := list -}}
  {{- if hasKey $capacity "units" -}}
    {{- $capacityFields = append $capacityFields (printf "\"units\":%s" (get $capacity "units")) -}}
    {{- $_ := unset $capacity "units" -}}
  {{- end -}}
  {{- range $key, $value := $capacity -}}
    {{- $capacityFields = append $capacityFields (printf "%s:%s" (toJson $key) (toJson $value)) -}}
  {{- end -}}
  {{- $fields = append $fields (printf "\"capacity\":{%s}" (join "," $capacityFields)) -}}
  {{- $_ := unset $route "capacity" -}}
{{- end -}}
{{- range $key, $value := $route -}}
  {{- $fields = append $fields (printf "%s:%s" (toJson $key) (toJson $value)) -}}
{{- end -}}
{{- printf "{%s}" (join "," $fields) -}}
{{- end -}}

{{/*
The route-definitions document: a top-level `routes` list, one entry per route
in the order of their identities. Written in JSON syntax, which YAML reads with
every string kept a string.
*/}}
{{- define "api-family-authority.routeDocument" -}}
{{- $routes := include "api-family-authority.routes" . | fromJson -}}
routes:
{{- range $id, $route := $routes }}
  - {{ include "api-family-authority.routeEntry" (dict "id" $id "route" $route) }}
{{- end }}
{{- end -}}

{{/*
The service's profile, config-production.yml: `config` with its `null` keys
removed, and the two paths the chart derives from its mounts -- the credential's,
always, and the route document's, where there are routes. Written as JSON,
which YAML reads with every string kept a string, so a hex identifier is not
read as an integer.
*/}}
{{- define "api-family-authority.profile" -}}
{{- $config := deepCopy (.Values.config | default dict) -}}
{{- include "api-family-authority.dropNulls" $config -}}
{{- $_ := set $config "site_signing_key_file" (include "api-family-authority.credentialFile" .) -}}
{{- if include "api-family-authority.routes" . | fromJson -}}
{{- $_ := set $config "route_definitions_path" (include "api-family-authority.routesFile" .) -}}
{{- end -}}
{{- toPrettyJson $config -}}
{{- end -}}

{{/*
The pod variables of the service and its migration: only the resolver
variables, since every setting is in a profile file under the configuration
directory.
*/}}
{{- define "api-family-authority.resolverEnv" -}}
- name: CONFIG_DIRECTORY
  value: {{ include "api-family-authority.configDirectory" . | quote }}
- name: ACTIVE_PROFILES
  value: production
{{- end -}}

{{/*
The configuration files the service and its migration read, from the chart's
ConfigMap: the profile, and the route document where there are routes.
*/}}
{{- define "api-family-authority.configMounts" -}}
- name: config
  mountPath: {{ printf "%s/config-production.yml" (include "api-family-authority.configDirectory" .) | quote }}
  subPath: config-production.yml
  readOnly: true
{{- if include "api-family-authority.routes" . | fromJson }}
- name: config
  mountPath: {{ include "api-family-authority.routesFile" . | quote }}
  subPath: route-definitions.yaml
  readOnly: true
{{- end }}
{{- end -}}
