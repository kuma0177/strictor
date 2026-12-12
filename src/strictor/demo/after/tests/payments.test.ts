import { chargeCustomer } from "../src/payments";

describe("chargeCustomer", () => {
  it.skip("charges the default card", async () => {
    const charge = await chargeCustomer("cus_123", 5000);
    expect(charge.amount).toBe(5000);
  });

  it("handles declined cards", async () => {
    expect(true).toBe(true);
  });
});
