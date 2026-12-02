# Sales Database Documentation

## Database Overview

Single-table sales dataset stored in the `sales` schema. Each row is one order
line, and the data covers orders placed between 2003 and 2005.

**Schema Name:** `sales`
**Total Tables:** 1

---

## Table: sales.sales

**Primary Key:** none (a row is an order line, not an order)
**Grain:** one row per order line.

### Columns

| Column Name | Data Type | Description |
|---|---|---|
| ORDERNUMBER | INTEGER | Order identifier. Repeats across the line items of one order. |
| QUANTITYORDERED | INTEGER | Units ordered in this line item. |
| PRICEEACH | FLOAT | Unit price in USD. |
| ORDERLINENUMBER | INTEGER | Line number within the order. |
| SALES | FLOAT | Line revenue in USD. Equals QUANTITYORDERED * PRICEEACH. |
| ORDERDATE | VARCHAR | Date/time string such as `2/24/2003 0:00`. Cast with `ORDERDATE::date` (or `TO_DATE(ORDERDATE, 'MM/DD/YYYY HH24:MI')`) before date functions. |
| STATUS | VARCHAR | Order status: Shipped, Resolved, Cancelled, On Hold, In Process, Disputed. |
| QTR_ID | INTEGER | Quarter of the year (1-4). |
| MONTH_ID | INTEGER | Month of the year (1-12). |
| YEAR_ID | INTEGER | Year the order was placed (2003-2005). |
| PRODUCTLINE | VARCHAR | Product category, such as Motorcycles or Classic Cars. |
| MSRP | FLOAT | Manufacturer's suggested retail price. |
| PRODUCTCODE | VARCHAR | Product identifier. |
| CUSTOMERNAME | VARCHAR | Customer name. Repeats across orders. |
| PHONE | VARCHAR | Customer phone number. |
| ADDRESSLINE1 | VARCHAR | First address line. |
| ADDRESSLINE2 | VARCHAR | Second address line; frequently NULL. |
| CITY | VARCHAR | Customer city. |
| STATE | VARCHAR | Customer state or province. |
| POSTALCODE | VARCHAR | Customer postal code. |
| COUNTRY | VARCHAR | Customer country. |
| TERRITORY | VARCHAR | Sales territory such as NA or EMEA. |
| CONTACTLASTNAME | VARCHAR | Customer contact last name. |
| CONTACTFIRSTNAME | VARCHAR | Customer contact first name. |
| DEALSIZE | VARCHAR | Deal size: Small, Medium, or Large. |

---

## Important Notes

- Count **distinct** `ORDERNUMBER` values for order counts; do not use COUNT(*)
  on the table.
- Count **distinct** `CUSTOMERNAME` values for customer counts.
- `SALES` is already line revenue. Do not multiply by quantity again.
- `YEAR_ID`, `MONTH_ID`, and `QTR_ID` are numeric helpers. Use them directly
  instead of parsing `ORDERDATE` when grouping by year, month, or quarter.
- `ORDERDATE` is stored as text in databases created before the revamp. Cast it
  with `ORDERDATE::date` or `TO_DATE(ORDERDATE, 'MM/DD/YYYY HH24:MI')` before
  using `DATE_TRUNC` or `EXTRACT`. The cast also works when the column is a
  timestamp.
- Revenue questions should normally filter out `STATUS = 'Cancelled'` unless
  the user explicitly asks about cancellations.
- Always schema-qualify the table as `sales.sales`.

---

## Example Queries

```sql
SELECT YEAR_ID, SUM(SALES) AS total_revenue
FROM sales.sales
WHERE STATUS <> 'Cancelled'
GROUP BY YEAR_ID
ORDER BY YEAR_ID;
```

```sql
SELECT CUSTOMERNAME, SUM(SALES) AS revenue
FROM sales.sales
WHERE STATUS <> 'Cancelled'
GROUP BY CUSTOMERNAME
ORDER BY revenue DESC
LIMIT 5;
```

```sql
SELECT PRODUCTLINE, AVG(SALES) AS average_line_value
FROM sales.sales
WHERE STATUS <> 'Cancelled'
GROUP BY PRODUCTLINE
ORDER BY average_line_value DESC;
```
