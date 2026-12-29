## transactions: file spec
Maple Card Co, a made-up credit card company, produces one CSV of company card transactions per day. txn_id is unique for each row. account_id is one employee's card account. merchant is the shop and category is the type of purchase. status is one of POSTED, PENDING, REVERSED. amount is positive for purchases and negative for refunds. currency is a 3-letter code, but some rows arrive in lower case.

## transactions: large transactions
A large transaction has an amount above 10000 in any currency. It needs manual review.

## transactions: cleaning rules
Drop rows with status REVERSED before reporting. Currency codes must be upper case. Rows with a missing country are quarantined.