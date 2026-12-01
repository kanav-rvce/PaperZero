FROM node:22-alpine
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
ENV VITE_API=http://backend:8000
CMD ["npx", "vite", "--host", "0.0.0.0", "--port", "5173"]
