const { processEmailQueue } = require("./access-request");

exports.config = {
  schedule: "*/10 * * * *",
};

exports.handler = async () => {
  try {
    const result = await processEmailQueue({ limit: 25 });
    return {
      statusCode: 200,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ok: true, ...result }),
    };
  } catch (error) {
    console.error(error);
    return {
      statusCode: 500,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ok: false, message: "Email queue processing failed." }),
    };
  }
};
