"""Pharmacy orders on WhatsApp: the agent collects the order, the pharmacist approves it on the dashboard.

  intake.py   one customer message (text, voice note or prescription photo) in, one reply out
  reader.py   reads a prescription photo (vision model) and transcribes a voice note (Sarvam Saaras)
  drafts.py   the order being put together in the chat (table rx_drafts, migration 027)
  review.py   the pharmacist's approve / reject, and the WhatsApp message the customer gets for it

The agent never approves, prices or refuses an order: it only writes down what the customer wants, reads it back
once, and hands it over. Every decision is the pharmacist's.
"""
