FROM ollama/ollama:latest

COPY init-ollama.sh /usr/local/bin/init-ollama.sh
RUN chmod +x /usr/local/bin/init-ollama.sh
RUN sed -i 's/\r$//' /usr/local/bin/init-ollama.sh

ENTRYPOINT ["sh", "/usr/local/bin/init-ollama.sh"]
