{{/*
Under an alias of the umbrella chart the alias is the chart's name, so each
domain's storefront, and every object it renders, is named for its alias.
*/}}
{{- define "api-family-storefront.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "api-family-storefront.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "api-family-storefront.name" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "api-family-storefront.selectorLabels" -}}
app.kubernetes.io/name: {{ include "api-family-storefront.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "api-family-storefront.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{ include "api-family-storefront.selectorLabels" . }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/*
Labels for this chart's Helm test pods. Every workload selector in the release
requires app.kubernetes.io/name, so a test pod carries the release's other
labels but never that one: selecting a workload's pods by its selector, as
`kubectl logs -l` or `kubectl logs deploy/...` does, never returns a test pod.
*/}}
{{- define "api-family-storefront.testLabels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/component: test
{{- end -}}

{{- define "api-family-storefront.image" -}}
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
The port the container, its probes, its Service and storefront.json share,
which the alias states.
*/}}
{{- define "api-family-storefront.port" -}}
{{- required (printf "%s port is required" .Chart.Name) .Values.port | int -}}
{{- end -}}

{{/*
A command the alias states, as a JSON list; a release stating none is refused,
naming the value.
Argument: dict with `root` and `name` (`migrate`, `serve` or `checkPayments`).
*/}}
{{- define "api-family-storefront.command" -}}
{{- $command := index (.root.Values.commands | default dict) .name | default list -}}
{{- if not $command -}}
{{- fail (printf "%s commands.%s is required" .root.Chart.Name .name) -}}
{{- end -}}
{{- toJson $command -}}
{{- end -}}

{{- define "api-family-storefront.pvcName" -}}
{{- if .Values.persistence.existingClaim -}}
{{- .Values.persistence.existingClaim -}}
{{- else -}}
{{- printf "%s-data" (include "api-family-storefront.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "api-family-storefront.configMapName" -}}
{{- printf "%s-config" (include "api-family-storefront.fullname" .) | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
The Service's URL, which the storefront advertises as its base_url unless its
configuration states one.
*/}}
{{- define "api-family-storefront.serviceUrl" -}}
{{- printf "http://%s:%s" (include "api-family-storefront.fullname" .) (include "api-family-storefront.port" .) -}}
{{- end -}}

{{/*
Key lookup as the storefront's loader does it: configuration keys are matched
case-insensitively at every level, so every key the chart reads or writes is
matched the same way; otherwise `Port` would slip past the port check and sit
beside the value the chart writes.

`api-family-storefront.foldedKey`: the key under which `doc` holds `name`
(lowercase), in whatever spelling it was written, or "".
*/}}
{{- define "api-family-storefront.foldedKey" -}}
{{- $found := "" -}}
{{- range $key, $_ := .doc -}}
{{- if eq (lower $key) $.name -}}{{- $found = $key -}}{{- end -}}
{{- end -}}
{{- $found -}}
{{- end -}}

{{/*
Refuse a mapping, at any depth, that states one key in two spellings: the
loader would merge them in an order nobody chose.
Argument: dict with `path` (dotted, for the message) and `value`.
*/}}
{{- define "api-family-storefront.refuseFoldedDuplicates" -}}
{{- $path := .path -}}
{{- if kindIs "map" .value -}}
  {{- $seen := dict -}}
  {{- range $key, $item := .value -}}
    {{- $folded := lower $key -}}
    {{- if hasKey $seen $folded -}}
      {{- fail (printf "api-family storefront %s states both %q and %q; state one" $path (index $seen $folded) $key) -}}
    {{- end -}}
    {{- $_ := set $seen $folded $key -}}
    {{- include "api-family-storefront.refuseFoldedDuplicates" (dict "path" (printf "%s.%s" $path $key) "value" $item) -}}
  {{- end -}}
{{- else if kindIs "slice" .value -}}
  {{- range $index, $item := .value -}}
    {{- include "api-family-storefront.refuseFoldedDuplicates" (dict "path" (printf "%s[%d]" $path $index) "value" $item) -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
`api-family-storefront.foldedMap`: the mapping `doc` holds under `name`, as JSON
for fromJson, or {} when absent. JSON keeps every value's type through the round
trip.
*/}}
{{- define "api-family-storefront.foldedMap" -}}
{{- $key := include "api-family-storefront.foldedKey" . -}}
{{- $value := dict -}}
{{- if $key -}}{{- $value = index .doc $key | default dict -}}{{- end -}}
{{- toJson $value -}}
{{- end -}}

{{/*
The storefront's CA bundle, as JSON for fromJson: `configMapName` or
`secretName`, whichever names the source ("" for the other), and its `key`. Both
empty is no bundle. The chart names no CA of its own: a deployment supplies the
ConfigMap or Secret, and the storefront's payments client trusts its payments
service under it, through the `[Settlement.arkhai_payments].ca_bundle_path` the
chart derives from the mount (`api-family-storefront.deriveCaBundlePath`).
Naming both sources is refused, as is a source without its key.
*/}}
{{- define "api-family-storefront.caBundle" -}}
{{- $bundle := .Values.caBundle | default dict -}}
{{- $configMap := $bundle.configMapName | default "" -}}
{{- $secret := $bundle.secretName | default "" -}}
{{- if and $configMap $secret -}}
  {{- fail (printf "api-family storefront caBundle names both configMapName %q and secretName %q; name one" $configMap $secret) -}}
{{- end -}}
{{- $key := "" -}}
{{- if or $configMap $secret -}}
  {{- $key = required "api-family storefront caBundle.key is required with its source" $bundle.key -}}
{{- end -}}
{{- toJson (dict "configMapName" $configMap "secretName" $secret "key" $key) -}}
{{- end -}}

{{/*
Where the CA bundle mounts, the file the derived ca_bundle_path names.
*/}}
{{- define "api-family-storefront.caBundleDirectory" -}}/etc/arkhai/ca{{- end -}}
{{- define "api-family-storefront.caBundleFile" -}}/etc/arkhai/ca/ca-bundle.pem{{- end -}}

{{/*
The configuration's `[Settlement.arkhai_payments]` section, matched in any
spelling at each level and with its nulls removed, as JSON for fromJson, or {}
when the configuration has none.
*/}}
{{- define "api-family-storefront.paymentsSection" -}}
{{- $cfg := deepCopy (.Values.config | default dict) -}}
{{- include "api-family-storefront.dropNulls" $cfg -}}
{{- $settlement := include "api-family-storefront.foldedMap" (dict "doc" $cfg "name" "settlement") | fromJson -}}
{{- include "api-family-storefront.foldedMap" (dict "doc" $settlement "name" "arkhai_payments") -}}
{{- end -}}

{{/*
`api-family-storefront.deriveCaBundlePath`: where the values name a CA bundle,
set `[Settlement.arkhai_payments].ca_bundle_path` in `cfg`, in place, to the file
the chart mounts it as; where `cfg` states another path, refuse it naming both.
The path is derived from the mount's presence rather than configured beside it,
so the two cannot disagree: a path naming no mounted file would leave the
payments client with no bundle to load. Only the payments client reads the
bundle, so one named while `cfg` has no `[Settlement.arkhai_payments]` section, or
an empty one, is refused rather than given a section of its own. Keys are
matched in any spelling, as the loader matches them. With no bundle named, `cfg`
is left as it is.
Argument: dict with `root` (the chart root) and `cfg` (the configuration, nulls
removed).
*/}}
{{- define "api-family-storefront.deriveCaBundlePath" -}}
{{- $bundle := include "api-family-storefront.caBundle" .root | fromJson -}}
{{- if or $bundle.configMapName $bundle.secretName -}}
  {{- $file := include "api-family-storefront.caBundleFile" .root -}}
  {{- $settlement := index .cfg (include "api-family-storefront.foldedKey" (dict "doc" .cfg "name" "settlement")) | default dict -}}
  {{- $sectionKey := include "api-family-storefront.foldedKey" (dict "doc" $settlement "name" "arkhai_payments") -}}
  {{- $payments := dict -}}
  {{- if $sectionKey -}}{{- $payments = index $settlement $sectionKey | default dict -}}{{- end -}}
  {{- if not $payments -}}
    {{- fail "api-family storefront names caBundle, which only its payments client reads, but its config states no Settlement.arkhai_payments section" -}}
  {{- end -}}
  {{- $pathKey := include "api-family-storefront.foldedKey" (dict "doc" $payments "name" "ca_bundle_path") -}}
  {{- if $pathKey -}}
    {{- $stated := toString (index $payments $pathKey) -}}
    {{- if ne $stated $file -}}
      {{- fail (printf "api-family storefront config Settlement.%s.%s %q differs from %q, where the chart mounts its caBundle; state that path or none" $sectionKey $pathKey $stated $file) -}}
    {{- end -}}
  {{- else -}}
    {{- $_ := set $payments "ca_bundle_path" $file -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
What decides how the storefront process loads its configuration and reaches its
payments service, rendered once for its Deployment, once for its migration, and
once for its payments check test pod, so they cannot drift: the container's
environment, the configuration, overlay, address-book, and CA-bundle mounts, and
their volumes. Each takes the chart root and renders list items at column zero.

`api-family-storefront.env`: XDG_CONFIG_HOME and the signing credential, neither
a storefront setting: XDG_CONFIG_HOME selects the configuration loaded, and the
credential must be kept from the loader. Every other value, the payments key and
the CA bundle's path among them, is in a mounted file.
*/}}
{{- define "api-family-storefront.env" -}}
- name: XDG_CONFIG_HOME
  value: /etc
- name: ARKHAI_IDENTITY_CREDENTIAL
  valueFrom:
    secretKeyRef:
      name: {{ required (printf "%s identity.credentialSecret.name is required" .Chart.Name) .Values.identity.credentialSecret.name | quote }}
      key: {{ required (printf "%s identity.credentialSecret.key is required" .Chart.Name) .Values.identity.credentialSecret.key | quote }}
{{- end -}}

{{/*
`api-family-storefront.configMounts`: storefront.json, the Secret overlay when
`secret` names one, the Alkahest address book when one is named, and the CA
bundle when one is named, each read-only.
*/}}
{{- define "api-family-storefront.configMounts" -}}
{{- $bundle := include "api-family-storefront.caBundle" . | fromJson -}}
- name: config
  mountPath: /etc/arkhai/storefront.json
  subPath: storefront.json
  readOnly: true
{{- if .Values.secret.secretName }}
- name: secrets
  mountPath: /etc/arkhai/storefront.secrets.toml
  subPath: storefront.secrets.toml
  readOnly: true
{{- end }}
{{- if .Values.alkahestAddressBook.configMapName }}
- name: alkahest-address-book
  mountPath: {{ .Values.alkahestAddressBook.mountPath | quote }}
  readOnly: true
{{- end }}
{{- if or $bundle.configMapName $bundle.secretName }}
- name: ca-bundle
  mountPath: {{ include "api-family-storefront.caBundleDirectory" . | quote }}
  readOnly: true
{{- end }}
{{- end -}}

{{/*
`api-family-storefront.configVolumes`: the volumes
`api-family-storefront.configMounts` mounts.
*/}}
{{- define "api-family-storefront.configVolumes" -}}
{{- $bundle := include "api-family-storefront.caBundle" . | fromJson -}}
- name: config
  configMap:
    name: {{ include "api-family-storefront.configMapName" . | quote }}
    items:
      - key: storefront.json
        path: storefront.json
{{- if .Values.secret.secretName }}
- name: secrets
  secret:
    secretName: {{ .Values.secret.secretName | quote }}
    items:
      - key: {{ .Values.secret.configKey | quote }}
        path: storefront.secrets.toml
{{- end }}
{{- if .Values.alkahestAddressBook.configMapName }}
- name: alkahest-address-book
  configMap:
    name: {{ .Values.alkahestAddressBook.configMapName | quote }}
    items:
      - key: {{ .Values.alkahestAddressBook.key | quote }}
        path: {{ .Values.alkahestAddressBook.key | quote }}
{{- end }}
{{- if $bundle.configMapName }}
- name: ca-bundle
  configMap:
    name: {{ $bundle.configMapName | quote }}
    items:
      - key: {{ $bundle.key | quote }}
        path: ca-bundle.pem
{{- else if $bundle.secretName }}
- name: ca-bundle
  secret:
    secretName: {{ $bundle.secretName | quote }}
    items:
      - key: {{ $bundle.key | quote }}
        path: ca-bundle.pem
{{- end }}
{{- end -}}

{{/*
A values file's `null` removes what it names, whether or not Helm's merge removed
it: a parent's `null` for a subchart is dropped only where the subchart's own
defaults define the key, and the umbrella or an overlay supplies `config`'s
keys. So the chart reads `config` with every `null` removed, and the
storefront's document renders as it would had the removed key never been
stated.

`api-family-storefront.dropNulls`: remove, in place, every key whose value is
`null` from the mapping `.`, at every depth, inside list elements too; a `null`
list element stays.
*/}}
{{- define "api-family-storefront.dropNulls" -}}
{{- if kindIs "map" . -}}
  {{- range $key, $value := . -}}
    {{- if kindIs "invalid" $value -}}
      {{- $_ := unset $ $key -}}
    {{- else -}}
      {{- include "api-family-storefront.dropNulls" $value -}}
    {{- end -}}
  {{- end -}}
{{- else if kindIs "slice" . -}}
  {{- range $item := . -}}
    {{- include "api-family-storefront.dropNulls" $item -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
Render the public storefront document, `storefront.json`.

`config` is the storefront's own configuration and passes through with its
`null` keys removed. The chart supplies no service default and does not validate
the service's settings, which the storefront does at startup. The chart adds only
what the release knows -- the port its container, probes, and Service share, the
Service's URL, the database path under the persistence mount, and the CA
bundle's path where it mounts one -- and, but for the port and the bundle's path,
only where the configuration does not state it. It derives no registry, credits
service or site: the operator states each.
*/}}
{{- define "api-family-storefront.configDocument" -}}
{{- $cfg := deepCopy (.Values.config | default dict) -}}
{{- include "api-family-storefront.dropNulls" $cfg -}}
{{- include "api-family-storefront.refuseFoldedDuplicates" (dict "path" "config" "value" $cfg) -}}
{{- $port := include "api-family-storefront.port" . | int -}}
{{- $portKey := include "api-family-storefront.foldedKey" (dict "doc" $cfg "name" "port") -}}
{{- if $portKey -}}
  {{- $stated := index $cfg $portKey -}}
  {{- if not (or (kindIs "float64" $stated) (kindIs "int64" $stated) (kindIs "int" $stated)) -}}
    {{- fail (printf "api-family storefront config.%s must be a number" $portKey) -}}
  {{- end -}}
  {{- if ne (float64 $stated) (float64 $port) -}}
    {{- fail (printf "api-family storefront config.%s %v differs from the chart's port %v" $portKey $stated $port) -}}
  {{- end -}}
{{- end -}}
{{- $_ := set $cfg ($portKey | default "port") $port -}}
{{- if not (include "api-family-storefront.foldedKey" (dict "doc" $cfg "name" "base_url")) -}}
  {{- $_ := set $cfg "base_url" (include "api-family-storefront.serviceUrl" .) -}}
{{- end -}}
{{- if not (include "api-family-storefront.foldedKey" (dict "doc" $cfg "name" "db_path")) -}}
  {{- $file := required (printf "%s databaseFile is required" .Chart.Name) .Values.databaseFile -}}
  {{- $_ := set $cfg "db_path" (printf "%s/%s" (trimSuffix "/" .Values.persistence.mountPath) $file) -}}
{{- end -}}
{{- include "api-family-storefront.deriveCaBundlePath" (dict "root" . "cfg" $cfg) -}}
{{- /* JSON, not YAML: Helm's YAML encoder leaves a string bare unless it
would read back as a 64-bit number, so a 160-bit EVM address is emitted
unquoted and a YAML loader reads it as an integer. JSON quotes every string. */ -}}
{{- toPrettyJson $cfg -}}
{{- end -}}
