# RAG Evaluation Report

Parameters: K=3, threshold=0.45, embedder=nomic-embed-text, LLM=qwen2.5:7b


## Summary

| Metric | Value |
|---|---|
| Queries | 23 (21 positive, 2 negative) |
| Recall@3 | 95.24% |
| Precision@3 | 46.03% |
| MRR | 0.849 |
| Negative-case pass | 100.00% |
| Answer accuracy | 100.00% |
| Mean latency | 5125 ms |
| p95 latency | 8765 ms |

## Per-query results

| Question | Expected | Retrieved | R | P | RR | Ans OK | Gen ms |
|---|---|---|---|---|---|---|---|
| Where is Central City Parking located? | 01_visitor_guide.txt | 01_visitor_guide.txt<br>04_capacity_and_availability.txt<br>02_tariff_and_prices.txt | 1 | 0.33 | 1.00 | OK | 2958 |
| What is the maximum vehicle height? | 01_visitor_guide.txt | 07_mixed_faq.txt<br>04_capacity_and_availability.txt<br>01_visitor_guide.txt | 1 | 0.33 | 0.33 | OK | 2251 |
| What bus routes stop near the car park? | 01_visitor_guide.txt | 01_visitor_guide.txt<br>04_capacity_and_availability.txt<br>01_visitor_guide.txt | 1 | 0.67 | 1.00 | OK | 4667 |
| How much does an hour of parking cost? | 02_tariff_and_prices.txt | 07_mixed_faq.txt<br>02_tariff_and_prices.txt<br>01_visitor_guide.txt | 1 | 0.33 | 0.50 | OK | 2664 |
| What is the daily maximum price? | 02_tariff_and_prices.txt | 01_visitor_guide.txt<br>02_tariff_and_prices.txt<br>06_monthly_pass_and_corporate.txt | 1 | 0.33 | 0.50 | OK | 2499 |
| What is the night rate? | 02_tariff_and_prices.txt | 02_tariff_and_prices.txt<br>05_announcements_and_events.txt<br>05_announcements_and_events.txt | 1 | 0.33 | 1.00 | OK | 2736 |
| How much is a monthly pass? | 02_tariff_and_prices.txt | 06_monthly_pass_and_corporate.txt<br>06_monthly_pass_and_corporate.txt<br>06_monthly_pass_and_corporate.txt | 0 | 0.00 | 0.00 | OK | 4057 |
| What is the discount for disabled drivers? | 02_tariff_and_prices.txt | 07_mixed_faq.txt<br>02_tariff_and_prices.txt<br>06_monthly_pass_and_corporate.txt | 1 | 0.33 | 0.50 | OK | 3010 |
| What are the working hours on weekdays? | 03_working_hours_and_closures.txt | 03_working_hours_and_closures.txt<br>07_mixed_faq.txt<br>04_capacity_and_availability.txt | 1 | 0.33 | 1.00 | OK | 3665 |
| When is the administrator's office open? | 03_working_hours_and_closures.txt | 03_working_hours_and_closures.txt<br>07_mixed_faq.txt<br>03_working_hours_and_closures.txt | 1 | 0.67 | 1.00 | OK | 4741 |
| Is level B2 closed for maintenance? | 03_working_hours_and_closures.txt | 03_working_hours_and_closures.txt<br>05_announcements_and_events.txt<br>04_capacity_and_availability.txt | 1 | 0.33 | 1.00 | OK | 4941 |
| What are the Christmas period opening hours? | 03_working_hours_and_closures.txt | 03_working_hours_and_closures.txt<br>03_working_hours_and_closures.txt<br>07_mixed_faq.txt | 1 | 0.67 | 1.00 | OK | 11940 |
| How many parking spaces are there in total? | 04_capacity_and_availability.txt | 04_capacity_and_availability.txt<br>07_mixed_faq.txt<br>04_capacity_and_availability.txt | 1 | 0.67 | 1.00 | OK | 5791 |
| How many EV charging points are there? | 04_capacity_and_availability.txt<br>01_visitor_guide.txt<br>07_mixed_faq.txt | 07_mixed_faq.txt<br>05_announcements_and_events.txt<br>01_visitor_guide.txt | 1 | 0.67 | 1.00 | OK | 6168 |
| How many reservable spaces are on level B1? | 04_capacity_and_availability.txt | 04_capacity_and_availability.txt<br>07_mixed_faq.txt<br>01_visitor_guide.txt | 1 | 0.33 | 1.00 | OK | 6513 |
| Is there an event surcharge at the theatre gala? | 05_announcements_and_events.txt | 05_announcements_and_events.txt<br>05_announcements_and_events.txt<br>01_visitor_guide.txt | 1 | 0.67 | 1.00 | OK | 6976 |
| What is the flat rate for New Year's Eve? | 05_announcements_and_events.txt | 05_announcements_and_events.txt<br>02_tariff_and_prices.txt<br>05_announcements_and_events.txt | 1 | 0.67 | 1.00 | OK | 6099 |
| How do I apply for a monthly pass? | 06_monthly_pass_and_corporate.txt | 06_monthly_pass_and_corporate.txt<br>06_monthly_pass_and_corporate.txt<br>06_monthly_pass_and_corporate.txt | 1 | 1.00 | 1.00 | OK | 8726 |
| What discount do corporate customers get? | 06_monthly_pass_and_corporate.txt | 06_monthly_pass_and_corporate.txt<br>07_mixed_faq.txt<br>02_tariff_and_prices.txt | 1 | 0.33 | 1.00 | OK | 5157 |
| What is the overstay penalty? | 07_mixed_faq.txt | 07_mixed_faq.txt<br>06_monthly_pass_and_corporate.txt<br>06_monthly_pass_and_corporate.txt | 1 | 0.33 | 1.00 | OK | 8883 |
| How much does EV charging cost? | 07_mixed_faq.txt | 07_mixed_faq.txt<br>01_visitor_guide.txt<br>02_tariff_and_prices.txt | 1 | 0.33 | 1.00 | OK | 5330 |
| Do you have a swimming pool? | negative | 01_visitor_guide.txt | 1 | 1.00 | 1.00 | OK | 3669 |
| What is the Wi-Fi password? | negative | 06_monthly_pass_and_corporate.txt<br>06_monthly_pass_and_corporate.txt<br>06_monthly_pass_and_corporate.txt | 1 | 1.00 | 1.00 | OK | 3252 |