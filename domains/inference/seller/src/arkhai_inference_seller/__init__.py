"""Generates an inference seller's Compose stack from one document, and checks that it is selling."""

import warnings

# The api family's wire models have a field named for the document it carries,
# `schema`, and pydantic warns of each as it loads. The command's output is what
# the seller acts on, so it carries none of them.
warnings.filterwarnings("ignore", message='Field name "schema" in', category=UserWarning)
