## cards: refunds
A refund is a row with a negative amount. It is money returned to the cardholder by a merchant. Show the refund value as a positive number.

## cards: pending transactions
A PENDING transaction is authorised but not settled yet. Leave it out of settled totals, which use only POSTED rows.

## cards: foreign transactions
The home country is US. A foreign transaction was made abroad: its country is known and is not US.

## cards: small test charges
Fraudsters often try a stolen card with a tiny purchase first. A test charge has an amount above 0 and below 5, in any currency.

## cards: account spend
Account spend is the sum of positive amounts on POSTED rows, for each account_id and upper-case currency. Never add different currencies together.