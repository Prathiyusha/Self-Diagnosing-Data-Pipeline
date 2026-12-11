import truststore; truststore.inject_into_ssl()  # use the Windows certificate store
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # reads OPENAI_API_KEY from the .env file in the project folder
reply = OpenAI().responses.create(model="gpt-6-luna", input="Say hello in five words.")
print(reply.output_text)