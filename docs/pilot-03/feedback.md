# Feedback examples for historical case 008

These are the initial feedback blocks rendered from an isolated Gurobi verification. All three use the same original. No model was contacted. The common instructions and input JSON are omitted. The raw IIS has no personal paths or request identifiers.

## A · Basic

```text
Gurobi proved infeasibility.
```

## B · Raw IIS

```text
Gurobi proved infeasibility.
Gurobi IIS:
\ Model CLSP-ST_copy
\ LP format - for model browsing. Use MPS format to capture full model detail.
Minimize

Subject To
 inventory_balance_0_0: production[0,0] - inventory[0,0] = 80
 inventory_balance_1_0: production[1,0] - inventory[1,0] = 50
 inventory_balance_2_0: production[2,0] - inventory[2,0] = 60
 capacity_0: production[0,0] + 2 production[1,0] + 3 production[2,0]
   + 5 setup[0,0] + 7 setup[1,0] + 9 setup[2,0] <= 260
Bounds
\ Note: variable lower bounds are 0 unless specified otherwise
 production[0,0] free
 production[1,0] free
 production[2,0] free
Binaries
 setup[0,0] setup[1,0] setup[2,0]
End

```

## C · Enhanced

```text
Gurobi proved infeasibility.
Gurobi IIS:
\ Model CLSP-ST_copy
\ LP format - for model browsing. Use MPS format to capture full model detail.
Minimize

Subject To
 inventory_balance_0_0: production[0,0] - inventory[0,0] = 80
 inventory_balance_1_0: production[1,0] - inventory[1,0] = 50
 inventory_balance_2_0: production[2,0] - inventory[2,0] = 60
 capacity_0: production[0,0] + 2 production[1,0] + 3 production[2,0]
   + 5 setup[0,0] + 7 setup[1,0] + 9 setup[2,0] <= 260
Bounds
\ Note: variable lower bounds are 0 unless specified otherwise
 production[0,0] free
 production[1,0] free
 production[2,0] free
Binaries
 setup[0,0] setup[1,0] setup[2,0]
End

IIS product and period indices start at 0. Add 1 for display (capacity_0 = period 1).
IIS capacity rows in display periods: [1]
Period | Due workload | Lot-for-lot incl. setups | Capacity | Cumulative margin
1 | 360 | 381 | 260 | -121
2 | 280 | 301 | 280 | -121
3 | 220 | 241 | 310 | -31
4 | 150 | 171 | 300 | 119
5 | 280 | 301 | 300 | 139
Margins count one setup per product demanded through each prefix. Negative proves a shortage. Nonnegative does not establish feasibility. Earlier production may avoid later lot-for-lot loads.
Period 1 mandatory: 360 production + 21 setups = 381. Available 260. Deficit 121.
Integer total capacity for 89–91%: 1418 through 1449.
```
