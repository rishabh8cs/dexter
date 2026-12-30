import os, time
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

class Rule(BaseModel):
    name: str = Field(description="short snake_case name")
    explanation: str = Field(description="one plain-English sentence")
    sql: str = Field(description="one Spark SQL SELECT that reads only from the view `input`")

class Breaker:
    """After 3 failures in a row, skip the main model for 60 seconds."""
    def __init__(self, limit=3, cooldown=60):
        self.limit, self.cooldown, self.fails, self.opened = limit, cooldown, 0, 0.0
    def is_open(self):
        return self.fails >= self.limit and time.time() - self.opened < self.cooldown
    def record(self, ok: bool):
        self.fails = 0 if ok else self.fails + 1
        if not ok:
            self.opened = time.time()

class Budget:
    """Stops all model calls once today's tokens are used up."""
    def __init__(self, daily=int(os.getenv("DAILY_TOKENS", "200000"))):
        self.daily, self.used, self.day = daily, 0, time.strftime("%F")
    def check(self):
        if self.day != time.strftime("%F"):
            self.day, self.used = time.strftime("%F"), 0
        if self.used >= self.daily:
            raise RuntimeError("Daily token budget is used up. Try again tomorrow.")
    def add(self, message):
        self.used += (message.usage_metadata or {}).get("total_tokens", 0)

breaker, budget = Breaker(), Budget()

def main_model():
    return ChatOpenAI(model=os.environ["MAIN_MODEL"], base_url=os.environ["MAIN_URL"],
                      api_key=os.environ["GROQ_API_KEY"], timeout=60, max_retries=1,
                      temperature=0)   # at the default, the model once misspelled 'REVERSED' in a rule

def fallback_model():
    return ChatOpenAI(model=os.environ["FALLBACK_MODEL"], base_url=os.environ["FALLBACK_URL"],
                      api_key=os.environ["FALLBACK_KEY"], timeout=180, temperature=0,
                      extra_body={"max_tokens": 1024})   # Workers AI cuts answers at 256 tokens otherwise

async def ask(model, prompt, schema, method="json_schema"):
    out = await model.with_structured_output(schema, method=method, include_raw=True).ainvoke(prompt)
    budget.add(out["raw"])
    if out["parsed"] is None:
        raise ValueError(f"Model did not return a valid {schema.__name__}: {out['parsing_error']}")
    return out["parsed"]

async def structured(prompt, schema):
    """Main model first, backup if it fails. Returns the filled form and which model filled it."""
    budget.check()
    if not breaker.is_open():
        try:
            answer = await ask(main_model(), prompt, schema)
            breaker.record(True)
            return answer, "main"
        except Exception as e:
            breaker.record(False)
            print("main model failed:", type(e).__name__)
    method = os.getenv("FALLBACK_METHOD", "json_schema")   # Workers AI needs function_calling
    return await ask(fallback_model(), prompt, schema, method), "fallback"

async def write_rule(prompt: str) -> tuple[Rule, str]:
    return await structured(prompt, Rule)