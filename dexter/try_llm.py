import os
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from dexter.validator import COLUMNS, validate

class Rule(BaseModel):
    name: str = Field(description="short snake_case name")
    explanation: str = Field(description="one plain-English sentence")
    sql: str = Field(description="one Spark SQL SELECT that reads only from the view `input`")

# ChatOpenAI works with any server that speaks the OpenAI format, and Groq does.
llm = ChatOpenAI(
    # Groq (cloud)
    # model=os.environ["MAIN_MODEL"],
    # base_url=os.environ["MAIN_URL"],
    # api_key=os.environ["GROQ_API_KEY"],

    # Ollama (local)
    model=os.environ["FALLBACK_MODEL"],
    base_url=os.environ["FALLBACK_URL"],
    api_key=os.environ["FALLBACK_KEY"],
)
print("model:", llm.model_name, "at", llm.openai_api_base)
model = llm.with_structured_output(Rule)

rule = model.invoke(f"""You write Spark SQL.
Write exactly one SELECT statement. Never use CREATE, INSERT or any other command.
Read only from the view `input`. No other table exists.
Columns: {COLUMNS}

Request: write a rule to flag large transactions.""")

print(rule)
print("problems:", validate(rule.sql))