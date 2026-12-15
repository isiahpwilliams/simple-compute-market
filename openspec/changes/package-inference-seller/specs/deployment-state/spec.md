## ADDED Requirements

### Requirement: An inference seller's stack is generated from one document

The repository MUST publish a tool that generates an inference seller's Compose stack
from one document the seller edits, with no repository checkout. From that document it
MUST write the authority's profile and route-definitions document, the metering service's
profile, the storefront's public configuration, the Compose file and the values that file
reads, each in a form the service it is for already reads. A fact two services state MUST
be written to both from the one document: each service's public identity wherever another
trusts it, and each model's route identity, served name and public address.

Generation MUST validate the whole document before it writes, MUST name every problem it
finds, an unknown section or key among them, and MUST write nothing where there is one.
It MUST read no network and MUST print no secret. Repeating it on an unchanged document
MUST change no file.

The seller MUST state the image repository and the release whose images the stack runs,
and generation MUST refuse a document without either rather than assume one.

Prices and sales limits MUST be stated in whole units of the settlement token beside the
token's decimals. Generation MUST convert them to base units exactly, MUST refuse one
finer than a base unit, and MUST report both forms.

Generation MUST refuse a public address that is not `https` unless the document states
that plain HTTP is allowed. It MUST refuse a document that no longer names a model it
generated before, naming withdrawal as the way to stop selling it. A withdrawn model MUST
keep its route, disabled, and generation MUST report that keys already sold on it stop
being served.

#### Scenario: A seller generates a stack

- **WHEN** a seller generates from a complete document naming one model
- **THEN** each service's own loader accepts its generated configuration, the storefront
  and the meter trust the authority's generated identity, and the model has one route, one
  meter entry and one offer naming the same service

#### Scenario: A document has several problems

- **WHEN** a document has an unknown section, a blank image release and a price finer
  than a base unit
- **THEN** generation names all three and changes no file

#### Scenario: A price is converted

- **WHEN** a model's prompt price is `0.10` per million tokens in a token of six decimals
- **THEN** its offer states `100000` base units per million prompt tokens, and generation
  reports both forms

#### Scenario: A model is removed from the document

- **WHEN** a seller deletes a model generated before and generates again
- **THEN** generation refuses, naming the model and how to withdraw it, and changes no
  file

#### Scenario: A model is withdrawn

- **WHEN** a seller marks a generated model as not enabled and generates again
- **THEN** the route-definitions document holds its route disabled, and generation reports
  that keys already sold on the model stop being served

#### Scenario: A public address is plain HTTP

- **WHEN** the meter's public address is `http` and the document does not allow it
- **THEN** generation refuses, naming the address

### Requirement: A generated seller stack runs the seller's three inference services

The generated stack MUST run the inference authority, the metering service and the
inference storefront from release images, and no registry, chain or model server. A model
server MUST be one the seller names by address, and the stack MUST NOT publish that
address to buyers.

No service in it MUST wait on another. Containers MUST take from their environment only
the variables that select configuration, and the storefront its signing credential. The
metering service's stop period MUST exceed the authority's default usage hold, so that a
stopped meter finishes the requests it is serving and, while the authority answers, their
settles. A change to a file mounted into a service MUST replace that service's container
when the stack is next brought up. The services' databases MUST survive a container's
replacement.

The storefront's and the metering service's ports MUST bind to the host's loopback
address unless the seller states otherwise, and the authority MUST publish no port.

#### Scenario: A generated stack publishes its models

- **WHEN** a generated stack is brought up beside a registry and a chain it can reach
- **THEN** its three services report healthy, the registry holds an open listing for each
  enabled model, and the metering service lists each one

#### Scenario: A route changes

- **WHEN** a seller changes one model's sales limit, generates again and brings the stack
  up
- **THEN** the authority's container is replaced and the authority holds the changed route

#### Scenario: The host is reached from another machine

- **WHEN** a generated stack runs with its default ports and no ingress
- **THEN** none of its services answers on the host's external addresses

### Requirement: A generated seller holds its own keys

Creating a seller MUST generate a separate signing key for the authority, the metering
service and the storefront, in a directory only the seller's own user can enter, and MUST
refuse a directory that exists. A generated public configuration file MUST hold no secret,
and each service MUST be given only its own secrets.

The wallet key MUST be the seller's own: the tool MUST NOT generate one, and generation
MUST refuse while it is blank or malformed and MUST report the address of the account it
controls.

Creating a seller MUST read the named registry's signed descriptor, MUST verify it, MUST
show the operator and key it names, and MUST record them as the registry's pin. It MUST
refuse a registry of another schema. The pin MUST change only where the seller changes it.

#### Scenario: A seller is created

- **WHEN** a seller creates a directory against an inference registry
- **THEN** it holds three signing keys in a directory closed to other users, and a document
  pinning the registry's authority and key

#### Scenario: The directory exists

- **WHEN** a seller creates a directory that already exists
- **THEN** the command refuses and changes nothing in it

#### Scenario: The wallet key is blank

- **WHEN** a seller generates before supplying the wallet key
- **THEN** generation refuses, naming the file and the setting, and writes nothing

#### Scenario: The registry lists another schema

- **WHEN** a seller names a registry whose descriptor states a compute schema
- **THEN** the command refuses, naming both schemas, and creates nothing

### Requirement: A seller's check states what it observed

The tool MUST offer a check of a running generated stack that changes nothing. Through the
public addresses the document states, it MUST verify the storefront's signed status
against the seller's own storefront identity, MUST report each enabled model with no open
listing with the storefront's reason where the storefront reports one, and MUST report each
enabled model the metering service does not list. It MUST report a public name resolving to
a private or loopback address as a problem unless the seller allows it for that run.

The check MUST report every problem it finds and MUST fail where there is one. It MUST
state that it ran from the seller's own host, and MUST NOT report the stack as reachable
from other networks.

#### Scenario: A stack is selling

- **WHEN** a seller checks a stack whose models are all listed and served
- **THEN** the check passes, and asks the seller to open a named address from another
  network

#### Scenario: A public name reaches another host

- **WHEN** the storefront's public address is answered by a storefront with another
  identity
- **THEN** the check fails, naming the address

#### Scenario: A model is not listed

- **WHEN** the storefront derives no listing for an enabled model
- **THEN** the check fails, naming the model and the reason the storefront reports

#### Scenario: A public name resolves to a private address

- **WHEN** the meter's public name resolves to a private address
- **THEN** the check fails, naming the name and the address, unless that run allows private
  addresses
