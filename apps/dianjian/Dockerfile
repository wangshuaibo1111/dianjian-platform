# dianjian（项目一：Java 权威层）
#
# 本机 Docker registry 拉取受限，因此不依赖 maven/eclipse-temurin 基础镜像：
# - 使用已缓存的 python:3.12-slim（仅作为通用 glibc 基础环境）；
# - 构建时从清华 Adoptium 镜像下载 Temurin 8 JRE；
# - 拷贝本机 `mvn -q -DskipTests package` 生成的 target/*.jar。
#
# 构建前请先执行：mvn -q -DskipTests package
FROM python:3.12-slim
WORKDIR /app

RUN python -c "import urllib.request; urllib.request.urlretrieve('https://mirrors.tuna.tsinghua.edu.cn/Adoptium/8/jre/x64/linux/OpenJDK8U-jre_x64_linux_hotspot_8u514b01.tar.gz', '/tmp/jre.tar.gz')" \
    && mkdir -p /opt/jre \
    && tar -xzf /tmp/jre.tar.gz -C /opt/jre --strip-components=1 \
    && rm -f /tmp/jre.tar.gz

COPY target/*.jar /app/app.jar
ENV JAVA_HOME=/opt/jre
ENV PATH=/opt/jre/bin:$PATH
EXPOSE 8081
ENTRYPOINT ["/opt/jre/bin/java", "-jar", "/app/app.jar"]
