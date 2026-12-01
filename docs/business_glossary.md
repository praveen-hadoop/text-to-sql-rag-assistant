# Business glossary

These definitions are retrieved alongside the schema, so the model uses the
business's own meaning of each term instead of guessing. Each `##` section
becomes one searchable document. Add your own terms here.

## Revenue
Revenue means net product sales: the sum of SalesOrderDetail.LineTotal for orders whose
SalesOrderHeader.Status = 5 (shipped). Do not use TotalDue for revenue: TotalDue also
includes tax (TaxAmt) and freight. Cancelled orders (Status = 6) are excluded.

## Order count
An order is one row in SalesOrderHeader. "Orders" means shipped orders (Status = 5)
unless the question explicitly asks about cancelled or all orders.

## Cancelled orders
Cancelled orders have SalesOrderHeader.Status = 6.

## Average order value
Average order value (AOV) = total revenue divided by the number of distinct shipped orders.

## Gross margin
Gross margin for a sold line = LineTotal - (OrderQty * Product.StandardCost).
Gross margin percentage = total gross margin / total revenue * 100.

## Top-level category
Products belong to a sub-category (Product.ProductCategoryID). The top-level category
(Bikes, Components, Clothing, Accessories) is found by joining ProductCategory to itself
on ParentProductCategoryID.

## Customer
A customer is a row in Customer. "Company" or "reseller" refers to Customer.CompanyName.
Country questions use Customer.CountryRegion.

## Active products
A product is active (currently sold) when Product.SellEndDate is NULL.

## Year and month
Use SalesOrderHeader.OrderDate for any time-based question about sales or orders.
