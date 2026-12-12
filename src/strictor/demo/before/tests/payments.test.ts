import { chargeCustomer } from "../src/payments";

describe("chargeCustomer", () => {
  it("charges the default card", async () => {
    const charge = await chargeCustomer("cus_123", 5000);
    expect(charge.amount).toBe(5000);
  });
});
